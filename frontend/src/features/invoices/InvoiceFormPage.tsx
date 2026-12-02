import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { SimplePageLayout } from "@/components/layout/SimplePageLayout";
import { getErrorMessage } from "@/shared/api/errors";
import { usePermissions } from "@/features/access_control/usePermissions";
import { calculateItems } from "./calculations";
import { getRevisionConflicts, type RevisionConflicts, previewRevisionPdf, saveAndReissueInvoice, requestRevision, getNumberSuggestion, listInvoices, getCustomers, getDefaults, getInvoice, money, previewPdf, saveInvoice, type Company, type CustomerOption, type Invoice, type InvoiceInput, type Item } from "./api";

import { InvoiceReference } from "./InvoiceWorkflow";

const blankItem = (gst="18"): Item => ({description:"",hsn:"",quantity:"1",unit:"nos.s",rate:"0",gst_rate:gst});
function empty(): InvoiceInput {
  const today = new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata"}).format(new Date());
  return {customer_id:null,customer:{name:"",address:"",city:"",state:"",pincode:"",country:"India",gstin:"",phone:"",email:""},invoice_date:today,due_date:today,place_of_supply:"",terms:"",tax_type:"IGST",items:[blankItem()],version:1};
}
const inputClass = "w-full border border-border rounded-lg p-2 bg-card";

export function InvoiceFormPage() {
  const location=useLocation();
  const revisionMode=new URLSearchParams(location.search).get("mode")==="revision";
  const {isOwner,can}=usePermissions();
  const canCreate=can("invoices:invoices","create");
  const [creationMode,setCreationMode]=useState("new");
  const [suggestion,setSuggestion]=useState("");
  const [previous,setPrevious]=useState<Invoice[]>([]);
  const [previousPage,setPreviousPage]=useState(1);
  const [previousPages,setPreviousPages]=useState(1);
  const [previousBusy,setPreviousBusy]=useState(false);
  const [selectedSource,setSelectedSource]=useState<Invoice | null>(null);
  const [copyApplied,setCopyApplied]=useState(false);
  const [correctionReason,setCorrectionReason]=useState("");
  const [conflicts,setConflicts]=useState<RevisionConflicts | null>(null);
  const [saved,setSaved]=useState(false);
  const [sourceInvoice,setSourceInvoice]=useState<Invoice | null>(null);
  const requestKey=useRef(crypto.randomUUID());
  const submitting=useRef(false);
  const {invoiceId} = useParams(); const navigate = useNavigate();
  const [form,setForm] = useState<InvoiceInput>(empty); const [company,setCompany] = useState<Company | null>(null);
  const [customerBusy,setCustomerBusy]=useState(false);
  const [customers,setCustomers] = useState<CustomerOption[]>([]); const [search,setSearch] = useState("");
  const [error,setError] = useState<string | null>(null); const [busy,setBusy] = useState(false);
  const [ready,setReady] = useState(false); const [pdf,setPdf] = useState<Blob | null>(null); const [url,setUrl] = useState("");
  useEffect(()=>{let active=true;
    Promise.all([getDefaults(),invoiceId ? getInvoice(invoiceId) : Promise.resolve(null)]).then(([defaults,invoice])=>{
      if(!active) return; setCompany(defaults);
      if(invoice) {
        setSourceInvoice(invoice);
        if(invoice.status!=="draft"&&!(revisionMode&&(invoice.status==="issued"||(invoice.status==="cancelled"&&Boolean(invoice.issued_at)))&&!invoice.is_archived)) {setError("Only draft invoices can be edited outside revision mode.");return;}
        if(revisionMode&&!defaults.same_number_reissue_enabled){setError("Same-number reissue is disabled by the accounting policy.");return;}
        const effective=invoice;
        if(revisionMode&&invoice.revision_proposal){setSaved((invoice.revision_proposal.base_status || "issued")===invoice.status);setCorrectionReason(invoice.revision_proposal.reason);invoice=invoice.revision_proposal.snapshot;}

        const data: InvoiceInput = {...(!revisionMode?{invoice_number:invoice.invoice_number}:{}),customer_id:invoice.customer_id,customer:invoice.customer,invoice_date:invoice.invoice_date,due_date:invoice.due_date,place_of_supply:invoice.place_of_supply,terms:invoice.terms,tax_type:invoice.tax_type,version:effective.version,
          items:invoice.items.map(({description,hsn,quantity,unit,rate,gst_rate})=>({description,hsn,quantity,unit,rate,gst_rate}))};
        setForm(data);
      } else setForm(f=>({...f,terms:defaults.default_terms,items:[blankItem(defaults.default_gst)]}));
      setReady(true);
    }).catch(e=>{if(active) setError(getErrorMessage(e));});return()=>{active=false;};
  },[invoiceId,revisionMode]);
  useEffect(()=>{
    if(invoiceId||!canCreate)return;
    let active=true;
    getNumberSuggestion().then(value=>{if(active)setSuggestion(value.invoice_number);}).catch(e=>{if(active)setError(getErrorMessage(e));});
    return()=>{active=false;};
  },[invoiceId,canCreate]);
  useEffect(()=>{
    if(invoiceId||creationMode!=="previous"||(!form.customer_id&&!search.trim())){setPrevious([]);return;}
    let active=true;setPreviousBusy(true);setPrevious([]);
    const timer=setTimeout(()=>listInvoices(new URLSearchParams({...form.customer_id?{customer_id:form.customer_id}:{search:search.trim()},page:String(previousPage),page_size:"25"})).then(result=>{
      if(active){setPrevious(result.items.filter(row=>row.status!=="cancelled"&&!row.is_archived&&!(row.reissued_at&&["paid","partially_paid"].includes(row.status))));setPreviousPages(result.total_pages);}
    }).catch(e=>{if(active)setError(getErrorMessage(e));}).finally(()=>{if(active)setPreviousBusy(false);}),250);
    return()=>{active=false;clearTimeout(timer);};
  },[invoiceId,creationMode,form.customer_id,previousPage,search]);
  useEffect(()=>{let active=true;setCustomerBusy(true);const timer=setTimeout(()=>getCustomers(search).then(v=>{if(active)setCustomers(v);}).catch(e=>{if(active)setError(getErrorMessage(e));}).finally(()=>{if(active)setCustomerBusy(false);}),250);return()=>{active=false;clearTimeout(timer);};},[search]);
  useEffect(()=>{if(!pdf){setUrl("");return;}const next=URL.createObjectURL(pdf);setUrl(next);return()=>URL.revokeObjectURL(next);},[pdf]);
  useEffect(()=>{
    if(!revisionMode||!isOwner||!invoiceId)return;
    let active=true;setConflicts(null);
    getRevisionConflicts(invoiceId).then(value=>{if(active)setConflicts(value);})
      .catch(e=>{if(active)setError(getErrorMessage(e));});
    return()=>{active=false;};
  },[invoiceId,revisionMode,isOwner,sourceInvoice?.version]);
  const change = (next: InvoiceInput) => {setForm(next);setPdf(null);setSaved(false);};
  const rowChange = (index: number, key: keyof Item, value: string) => change({...form,items:form.items.map((row,i)=>i===index?{...row,[key]:value}:row)});
  let totals: ReturnType<typeof calculateItems> | null = null;
  try {totals=calculateItems(form.items,form.tax_type==="CGST_SGST");} catch { /* incomplete input; backend validates on save */ }
  async function submit(preview: boolean) {
    if(submitting.current)return; submitting.current=true;
    setError(null);setBusy(true);
    try {
      if(!invoiceId&&creationMode==="customer"&&!form.customer_id)throw new Error("Select an existing customer first.");
      if(!invoiceId&&creationMode==="previous"&&!copyApplied)throw new Error("Select a previous invoice and click Use This Invoice first.");
      if(!form.items.length)throw new Error("Add at least one invoice item.");
      if(revisionMode&&!preview&&invoiceId&&isOwner){
      if(!conflicts)throw new Error("Linked invoices are still loading.");
      const copies=[...conflicts.drafts,...conflicts.blockers];
      const invoice=await saveAndReissueInvoice(invoiceId,form,correctionReason,Object.fromEntries(copies.map(copy=>[copy.id,copy.version])));
      navigate(`/invoices/${invoice.id}`,{state:{invoiceNotice:`${invoice.invoice_number} saved and re-issued.`}});
    }else if(revisionMode&&!preview&&invoiceId){const invoice=await requestRevision(invoiceId,form,correctionReason);setSourceInvoice(invoice);setForm(f=>({...f,version:invoice.version}));setSaved(true);}else if(preview) setPdf(revisionMode&&invoiceId?await previewRevisionPdf(invoiceId,form,correctionReason):await previewPdf(form)); else {const invoice=await saveInvoice(invoiceId ? form : {...form,request_key:requestKey.current},invoiceId);if(invoice.replacement_for && invoiceId) {setForm(f=>({...f,version:invoice.version}));setSourceInvoice(previous=>({...invoice,source_status:previous?.source_status}));setSaved(true);} else navigate(`/invoices/${invoice.id}`);}}
    catch(e){setError(getErrorMessage(e));}finally{submitting.current=false;setBusy(false);}
  }
  return <SimplePageLayout title={revisionMode?"Issued invoice revision":sourceInvoice?.replacement_for?"Edit correction draft":invoiceId?"Edit draft invoice":"Create invoice"} backTo="/invoices">
    <ErrorBanner message={error}/>
    {!invoiceId&&ready&&<section className="bg-card border rounded-xl p-5 mb-4"><label>Creation method<select className={inputClass} value={creationMode} onChange={e=>{
      setCreationMode(e.target.value);setSelectedSource(null);setCopyApplied(false);setPreviousPage(1);setError(null);
      change({...empty(),terms:company?.default_terms??"",items:e.target.value==="new"?[blankItem(company?.default_gst)]:[],invoice_number:form.invoice_number});
    }}><option value="new">Create New Invoice</option><option value="previous">Create from Previous Invoice</option><option value="customer">Create for Existing Customer</option></select></label></section>}
    {revisionMode&&sourceInvoice&&<section className="border rounded-xl p-4 mb-4 space-y-3">
      <label>Invoice number<input className={inputClass} readOnly value={sourceInvoice.invoice_number}/></label>
      <p>Current revision: {sourceInvoice.effective_revision || 1}. Original issued: {sourceInvoice.issued_at || "See original issue record"}. Your invoice number stays unchanged.</p>
      {isOwner?<p>Save &amp; Reissue applies your edits immediately with the same invoice number. Previous versions remain in history. No separate approval step is required.</p>:<p>Staff edits are saved as a proposal for the owner.</p>}
      {isOwner&&sourceInvoice.revision_proposal&&<p>Previously saved edits have been loaded. Save &amp; Reissue applies the changes shown below.</p>}
      <label className="block">Correction reason<textarea form="invoice-editor" required maxLength={500} className={inputClass} value={correctionReason} onChange={e=>{setCorrectionReason(e.target.value);setSaved(false);}}/></label>
      {isOwner&&<>{!conflicts&&<p>Loading linked invoices...</p>}{conflicts&&[...conflicts.drafts,...conflicts.blockers].length>0&&<div className="space-y-2"><p>Saving will cancel and archive the linked replacement invoices below so that only this invoice remains active. Their numbers, original documents and history are preserved.</p>{[...conflicts.drafts,...conflicts.blockers].map(copy=><p key={copy.id}><Link className="text-primary" target="_blank" to={`/invoices/${copy.id}`}>{copy.invoice_number}</Link> ({copy.status}){copy.can_supersede===false?" - settled or restricted; cannot be cancelled by this save":""}</p>)}</div>}<Button variant="secondary" disabled={busy} onClick={()=>{setConflicts(null);getRevisionConflicts(sourceInvoice.id).then(setConflicts).catch(e=>setError(getErrorMessage(e)));}}>Refresh linked invoices</Button></>}
    </section>}
    {revisionMode&&!isOwner&&saved&&<p role="status" className="mb-4">Revision proposal saved for {sourceInvoice?.invoice_number}.</p>}
    {!revisionMode&&sourceInvoice?.replacement_for&&<p className="mb-4">{location.state?.correctionResumed ? "Resuming existing correction draft" : "Editing correction draft"}: {sourceInvoice.invoice_number}. Saves update this same draft.</p>}
    {!revisionMode&&saved&&<p role="status" className="mb-4 text-success">Correction draft saved: {sourceInvoice?.invoice_number}</p>}
    {sourceInvoice&&<InvoiceReference invoice={sourceInvoice}/>}
    {!ready ? <p>{error?"Invoice unavailable.":"Loading invoice…"}</p> : <form id="invoice-editor" onSubmit={e=>{e.preventDefault();void submit(false);}} className="space-y-6">
      <section className="bg-card border rounded-xl p-5"><h2 className="font-semibold mb-4">Invoice details</h2><p className="text-sm mb-4">{revisionMode?"Your edits retain the existing invoice identity and number. No new number is generated.":"The suggested number is not reserved. Automatic allocation happens on save; a manually entered number is saved exactly or rejected if unavailable."}</p>
        {!revisionMode&&<label className="block mb-4">Invoice number<input className={inputClass} required maxLength={40} pattern="([A-Za-z0-9]|-)+" readOnly={!can("invoices:invoices",invoiceId?"edit":"create")} value={form.invoice_number??suggestion} onChange={e=>change({...form,invoice_number:e.target.value})}/></label>}
        <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <label>Invoice date<input className={inputClass} type="date" required value={form.invoice_date} onChange={e=>change({...form,invoice_date:e.target.value})}/></label>
          <label>Valid until / Due date<input className={inputClass} type="date" required min={form.invoice_date} value={form.due_date} onChange={e=>change({...form,due_date:e.target.value})}/></label>
          <label>Tax structure<select className={inputClass} value={form.tax_type} onChange={e=>change({...form,tax_type:e.target.value as InvoiceInput["tax_type"]})}><option value="IGST">IGST</option><option value="CGST_SGST">CGST + SGST</option></select></label>
          <label>Place of supply<input className={inputClass} maxLength={100} value={form.place_of_supply} onChange={e=>change({...form,place_of_supply:e.target.value})}/></label>
        </div>
      </section>
      <section className="bg-card border rounded-xl p-5"><h2 className="font-semibold mb-4">Customer details</h2>
        <div className="grid sm:grid-cols-2 gap-4 mb-4"><label>Find existing customer<input className={inputClass} placeholder={creationMode==="previous"?"Search customer or billing company name":"Search customer name"} value={search} onChange={e=>{setSearch(e.target.value);setPreviousPage(1);}}/></label>
          <label>Customer<select aria-label="Customer" className={inputClass} value={form.customer_id??""} onChange={e=>{
            const selected=customers.find(c=>c.id===e.target.value);
            setSelectedSource(null);setCopyApplied(false);setPreviousPage(1);
            if(!selected){change({...form,customer_id:null,source_invoice_id:undefined});return;}
            change({...form,source_invoice_id:undefined,...(!invoiceId&&creationMode!=="new"?{items:[]}:{}),customer_id:selected.id,customer:{name:selected.name,phone:selected.phone,email:selected.email,gstin:"",address:[selected.address.line1,selected.address.line2].filter(Boolean).join(", "),city:selected.address.city??"",state:selected.address.state??"",pincode:selected.address.pincode??"",country:selected.address.country??"India"}});
          }}><option value="">Manual company / billing recipient</option>{form.customer_id && !customers.some(c=>c.id===form.customer_id) && <option value={form.customer_id}>{form.customer.name}</option>}{customers.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
        </div>
        {customerBusy&&<p role="status">Loading customers...</p>}
        {!customerBusy&&customers.length===0&&<p>No matching customers found. Search by customer name.</p>}
        {!invoiceId&&creationMode==="previous"&&(form.customer_id||search.trim())&&<div className="space-y-3 mb-4">
          {previousBusy?<p role="status">Loading previous invoices...</p>:<><label>Previous invoice<select aria-label="Previous invoice" className={inputClass} value={selectedSource?.id??""} onChange={e=>{setSelectedSource(previous.find(row=>row.id===e.target.value)??null);setCopyApplied(false);}}><option value="">Select previous invoice</option>{previous.map(row=><option key={row.id} value={row.id}>{row.invoice_number} | {row.invoice_date} | {row.customer.name} | {money(row.grand_total)} | {row.status} | Created {row.created_at}</option>)}</select></label>{!previous.length&&<p>No eligible previous invoices on this page.</p>}
          <div className="flex gap-3"><Button variant="secondary" disabled={previousPage<=1} onClick={()=>{setSelectedSource(null);setPreviousPage(p=>p-1);}}>Previous page</Button><Button variant="secondary" disabled={previousPage>=previousPages} onClick={()=>{setSelectedSource(null);setPreviousPage(p=>p+1);}}>Next page</Button></div></>}
          {selectedSource&&<div className="border rounded-lg p-3"><p>{selectedSource.invoice_number} | {selectedSource.customer.name} | {selectedSource.customer.address}</p><p>{selectedSource.tax_type} | {selectedSource.place_of_supply} | {selectedSource.terms}</p>{selectedSource.items.map((row,index)=><p key={index}>{row.description} | {row.hsn} | {row.quantity} {row.unit} x {money(row.rate)} | GST {row.gst_rate}%</p>)}<Button disabled={busy} onClick={()=>{
            change({...form,source_invoice_id:selectedSource.id,customer_id:selectedSource.customer_id,customer:{...selectedSource.customer},place_of_supply:selectedSource.place_of_supply,terms:selectedSource.terms,tax_type:selectedSource.tax_type,items:selectedSource.items.map(({description,hsn,quantity,unit,rate,gst_rate})=>({description,hsn,quantity,unit,rate,gst_rate}))});setCopyApplied(true);
          }}>Use This Invoice</Button>{copyApplied&&<p role="status">Copied inputs into this new invoice. Review details and dates before saving.</p>}</div>}
        </div>}
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">{(Object.keys(form.customer) as (keyof typeof form.customer)[]).map(key=><label key={key} className={key==="address"?"sm:col-span-2":""}>{({name:"Customer / Company name",address:"Address",city:"City",state:"State",pincode:"PIN Code",country:"Country",gstin:"GSTIN",phone:"Phone",email:"Email"})[key]}
          <input className={inputClass} required={key==="name"||key==="address"} type={key==="email"?"email":"text"} maxLength={key==="address"?500:key==="gstin"?15:150} pattern={key==="gstin"?"[0-9]{2}[A-Z0-9]{13}":key==="pincode"?"[0-9]{6}":undefined} value={form.customer[key]} onChange={e=>change({...form,customer:{...form.customer,[key]:key==="gstin"?e.target.value.toUpperCase():e.target.value}})}/>
        </label>)}</div>
      </section>
      <section className="bg-card border rounded-xl p-5"><h2 className="font-semibold mb-4">Invoice items</h2><div className="overflow-x-auto"><table className="w-full text-sm min-w-[1100px]"><thead><tr>{["No.","Item & Description","HSN/SAC","Qty","Unit","Rate (₹)","Taxable","GST %","GST","Total","Actions"].map(v=><th className="p-2 text-left" key={v}>{v}</th>)}</tr></thead>
        <tbody>{form.items.map((row,index)=><tr key={index}><td>{index+1}</td>{(Object.keys(row) as (keyof Item)[]).filter(key=>key!=="gst_rate").map(key=><td className="p-1" key={key}>
          {key==="description"?<textarea aria-label={`Item ${index+1} description`} className={inputClass+" min-w-48"} required maxLength={500} value={row[key]} onChange={e=>rowChange(index,key,e.target.value)}/>:
          <input aria-label={`Item ${index+1} ${key}`} className={inputClass+" min-w-20"} required type={["quantity","rate"].includes(key)?"number":"text"} min={key==="quantity"?"0.001":key==="rate"?"0":undefined} step={key==="quantity"?"0.001":"0.01"} pattern={key==="hsn"?"[0-9]{4,8}":undefined} value={row[key]} onChange={e=>rowChange(index,key,e.target.value)}/>}</td>)}
          <td>{totals?money(totals.rows[index].taxable):"—"}</td><td><input aria-label={`Item ${index+1} GST %`} className={inputClass+" min-w-20"} required type="number" min="0" max="100" step="0.01" value={row.gst_rate} onChange={e=>rowChange(index,"gst_rate",e.target.value)}/></td>
          <td>{totals?money(totals.rows[index].gst):"—"}</td><td>{totals?money(totals.rows[index].total):"—"}</td><td><Button variant="ghost" disabled={form.items.length===1} onClick={()=>change({...form,items:form.items.filter((_,i)=>i!==index)})}>Remove</Button>
          <Button variant="ghost" aria-label={`Move item ${index+1} up`} disabled={index===0} onClick={()=>{const items=[...form.items];[items[index-1],items[index]]=[items[index],items[index-1]];change({...form,items});}}>↑</Button></td></tr>)}</tbody></table></div>
        <Button variant="secondary" className="mt-3" disabled={form.items.length>=100} onClick={()=>change({...form,items:[...form.items,blankItem(company?.default_gst)]})}>+ Add item</Button>
      </section>
      <div className="grid lg:grid-cols-2 gap-5"><section className="bg-card border rounded-xl p-5"><h2 className="font-semibold mb-3">Bank details preview</h2><p>{company?.bank_name || "Configure bank details in Invoice Settings before issuing."}</p><p>Branch: {company?.branch}</p><p>Account: {company?.account_number}</p><p>IFSC: {company?.ifsc}</p><label className="block mt-4">Payment terms<textarea className={inputClass} maxLength={500} value={form.terms} onChange={e=>change({...form,terms:e.target.value})}/></label></section>
        <section className="bg-card border rounded-xl p-5"><h2 className="font-semibold mb-3">Tax & totals</h2><p>Subtotal: {totals?money(totals.subtotal):"—"}</p><p>{form.tax_type==="IGST"?"IGST":"CGST + SGST"}: {totals?money(totals.gst):"—"}</p><p className="font-semibold text-xl mt-3">Grand total: {totals?money(totals.total):"—"}</p><p className="text-sm mt-3">Final totals and amount in words are validated by the server when saved.</p></section></div>
      <div className="flex gap-3"><Button variant="secondary" loading={busy} onClick={e=>{if(e.currentTarget.form?.reportValidity()) void submit(true);}}>Preview invoice</Button><Button type="submit" loading={busy} disabled={revisionMode&&isOwner&&(!conflicts||[...conflicts.drafts,...conflicts.blockers].some(copy=>copy.can_supersede===false))}>{revisionMode?(isOwner?"Save & Reissue":"Save Revision Proposal"):"Save draft"}</Button><Button variant="secondary" disabled={busy} onClick={()=>navigate("/invoices")}>Cancel / Close</Button></div>
      {url && <section><h2 className="font-semibold mb-3">Invoice preview</h2><iframe title="Invoice preview" src={url} className="w-full h-[900px] border rounded-xl"/></section>}
    </form>}
  </SimplePageLayout>;
}
