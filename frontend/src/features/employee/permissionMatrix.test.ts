import { describe, expect, it } from "vitest";
import type { Permission } from "@/features/access_control/api";
import { PERMISSION_MATRIX_ROWS, buildMatrixGrants } from "./permissionMatrix";

const recruitmentPermission: Permission = {
  id: "permission-recruitment",
  module: "insurance_management",
  resource: "recruitment",
  actions: ["view", "create", "edit", "assign", "approve"],
  label: "Recruitment Leads",
};

describe("employee permission matrix", () => {
  it("exposes the existing Recruitment and Advisor permission resource", () => {
    expect(PERMISSION_MATRIX_ROWS).toContainEqual({
      module: "insurance_management",
      resource: "recruitment",
      label: "Recruitment Leads",
    });
  });

  it("saves Recruitment view/create/edit grants through the normal Employee editor", () => {
    expect(
      buildMatrixGrants(
        [recruitmentPermission],
        { [recruitmentPermission.id]: new Set(["view", "create", "edit"]) },
      ),
    ).toEqual([
      {
        permission_id: recruitmentPermission.id,
        granted_actions: ["view", "create", "edit"],
      },
    ]);
  });
});


it("preserves scopes, advanced actions and an inherited child override on save", () => {
 const catalog: Permission[] = [
  {id:"root",label:null,module:"leads",resource:"__module__",node_type:"module",actions:["view","create","edit"]},
  {id:"lead",label:null,module:"leads",resource:"leads",parent_resource:"__module__",actions:["view","edit","assign","export"]},
 ];
 const previous = [{permission_id:"root",granted_actions:["view"],module_enabled:true}, {permission_id:"lead",granted_actions:["edit","assign","export"],department_ids:["dept"],branch_ids:["branch"]}];
 expect(buildMatrixGrants(catalog, {root:new Set(["view","module:enabled"]),lead:new Set(["edit","assign","export"])}, previous)).toEqual(previous);
});
it("preserves grants outside the basic matrix without adding module disables", () => {
 const catalog: Permission[] = [{id:"call",label:null,module:"voice_assistant",resource:"calls",actions:["view"]},{id:"root",label:null,module:"leads",resource:"__module__",node_type:"module",actions:["view"]}];
 const previous=[{permission_id:"call",granted_actions:["view"],branch_ids:["branch"]}];
 expect(buildMatrixGrants(catalog, {}, previous)).toEqual(previous);
});
