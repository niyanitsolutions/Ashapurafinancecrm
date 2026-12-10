import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ApplicationProfileFields } from "./applicationProfile";
import type { FormDefinition } from "./api";

it("reuses visible configured identity fields and retains optional profile fields",()=>{
 const schema={fields:[{key:"full_name_as_per_pan_card",label:"Applicant",field_type:"text"}]} as FormDefinition;
 render(<ApplicationProfileFields schema={schema} data={{}} values={{email:"saved@example.com",has_pan_number:true}} onChange={vi.fn()}/>);
 expect(screen.queryByLabelText("Full Name")).not.toBeInTheDocument();
 expect(screen.getByLabelText("Email")).toHaveValue("saved@example.com");
 expect(screen.getByLabelText("PAN Number")).toHaveAttribute("placeholder","Saved securely; leave blank to keep");
 expect(screen.getByLabelText("Date of Birth")).not.toBeRequired();
});
it("collects a required name when a schema hides its own name field",()=>{
 const schema={fields:[{key:"full_name",hidden:true,field_type:"text"}]} as FormDefinition;
 render(<ApplicationProfileFields schema={schema} data={{}} values={{}} onChange={vi.fn()}/>);
 expect(screen.getByLabelText("Full Name")).toBeRequired();
});
it("reuses the shipped PAN, Aadhaar, email and residential-address fields",()=>{
 const schema={fields:["pan_card_number","aadhaar_card_number","email_id","current_residential_address_with_pin_code"].map(key=>({key,field_type:"text"}))} as FormDefinition;
 render(<ApplicationProfileFields schema={schema} data={{}} values={{}} onChange={vi.fn()}/>);
 for(const label of ["PAN Number","Aadhaar Number","Email","Address Line 1"]) expect(screen.queryByLabelText(label)).not.toBeInTheDocument();
 expect(screen.getByLabelText("City")).not.toBeRequired();
});
