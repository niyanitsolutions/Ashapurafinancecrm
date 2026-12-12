import io
import json
from html import escape

from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import ValidationError

from .schemas import STAGES
from .service import public


def text(value):
    if isinstance(value, (dict, list)):
        return json.dumps(public(value), ensure_ascii=False)
    return "" if value is None else str(value)


def cell(value):
    value = text(value)
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


async def render(tracker, criteria, actor, kind, include_history):
    records = (await tracker.listing(criteria, actor, export=True))["items"]
    ids = [row["id"] for row in records]
    comments = activity = []
    if include_history:
        query = {"scope_id": tracker.scope, "task_id": {"$in": ids}}
        comments = public(
            await tracker.db.development_comments.find(query)
            .sort([("created_at", -1), ("_id", -1)])
            .limit(10001)
            .to_list(None)
        )
        activity = public(
            await tracker.db.development_activity_logs.find(query)
            .sort([("created_at", -1), ("_id", -1)])
            .limit(10001)
            .to_list(None)
        )
        if max(len(comments), len(activity)) > 10000:
            raise ValidationError("Refine filters to export at most 10,000 history entries.")
    return await run_in_threadpool(build, records, comments, activity, kind, include_history)


def build(records, comments, activity, kind, include_history):
    headings = ["Task", "Overall Status", "Developer"]
    for label in STAGES.values():
        headings += [label, label + " Due", label + " Completed"]
    rows = []
    for record in records:
        stages = {stage["type"]: stage for stage in record["stages"]}
        row = [record["name"], record["overall_status"], record["developer_name"]]
        for stage_type in STAGES:
            stage = stages[stage_type]
            row += [
                stage["status"],
                (stage["due_date"] or "")[:10],
                (stage["completed_date"] or "")[:10],
            ]
        rows.append(row)
    stream = io.BytesIO()
    if kind == "xlsx":
        book = Workbook()
        sheet = book.active
        sheet.title = "Dev Tracker"
        sheet.append(headings)
        for row in rows:
            sheet.append([cell(value) for value in row])
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = 25
        if include_history:
            for title, entries, columns in [
                (
                    "Comments",
                    comments,
                    ["task_id", "stage_id", "text", "author_id", "author_name", "created_at"],
                ),
                (
                    "Activity",
                    activity,
                    [
                        "task_id",
                        "stage_id",
                        "action",
                        "before",
                        "after",
                        "actor_id",
                        "actor_name",
                        "created_at",
                    ],
                ),
            ]:
                page = book.create_sheet(title)
                page.append(columns)
                for entry in entries:
                    page.append([cell(entry.get(key)) for key in columns])
        book.save(stream)
    else:
        styles = getSampleStyleSheet()
        normal = styles["BodyText"]
        normal.fontSize = 8

        def paragraph(value):
            return Paragraph(escape(text(value)).replace("\n", "<br/>"), normal)

        content = [Paragraph("AFS Financial CRM - Dev Tracker", styles["Title"]), Spacer(1, 12)]
        table_rows = [
            [
                paragraph(value)
                for value in ["Task / Developer", "Overall", "Stage", "Status", "Due", "Completed"]
            ]
        ]
        for record in records:
            stages = {stage["type"]: stage for stage in record["stages"]}
            for stage_type, label in STAGES.items():
                stage = stages[stage_type]
                table_rows.append(
                    [
                        paragraph(value)
                        for value in [
                            record["name"] + "\n" + record["developer_name"],
                            record["overall_status"],
                            label,
                            stage["status"],
                            (stage["due_date"] or "")[:10],
                            (stage["completed_date"] or "")[:10],
                        ]
                    ]
                )
        table = Table(table_rows, colWidths=[190, 90, 125, 90, 90, 90], repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#FFF1E6")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.3, colors.lightgrey),
                ]
            )
        )
        content.append(table)
        if include_history:
            names = {row["id"]: row["name"] for row in records}
            stages = {
                stage["id"]: STAGES[stage["type"]] for row in records for stage in row["stages"]
            }
            for title, entries in [("Comments", comments), ("Activity", activity)]:
                content += [Spacer(1, 12), Paragraph(title, styles["Heading2"])]
                for entry in entries:
                    description = entry.get("text") or entry.get("action", "") + ": " + text(
                        entry.get("before")
                    ) + " -> " + text(entry.get("after"))
                    content.append(
                        paragraph(
                            f"{names[entry['task_id']]} / {stages.get(entry.get('stage_id'), 'Task')} / {entry.get('author_name') or entry.get('actor_name')} / {entry['created_at']}\n{description}"
                        )
                    )
        SimpleDocTemplate(stream, pagesize=landscape(A4), rightMargin=20, leftMargin=20).build(
            content
        )
    return stream.getvalue()
