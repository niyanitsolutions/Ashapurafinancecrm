import { render,screen } from "@testing-library/react";
import { expect,it } from "vitest";
import { ApplicationProfileFields } from "./applicationProfile";
import type { FormDefinition } from "./api";
it("removes the duplicate profile section but keeps the required name fallback",()=>{
 render(<ApplicationProfileFields schema={{fields:[]} as unknown as FormDefinition} data={{}} values={{full_name:"Existing Name",aadhaar_number:"historical"}} onChange={()=>{}} />);
 expect(screen.getByLabelText("Full Name")).toHaveValue("Existing Name");
 expect(screen.getByLabelText("Full Name")).toBeRequired();
 expect(screen.queryByText("Your Details")).not.toBeInTheDocument();
 for(const label of ["Aadhaar Number","Address Line 2","City","State","Pincode","Country"])expect(screen.queryByLabelText(label)).not.toBeInTheDocument();
});
it.each(["full_name","full_name_as_per_pan_card","applicant_name_as_per_pan_card","applicant_name"])("does not duplicate the product identity alias %s",key=>{
 render(<ApplicationProfileFields schema={{fields:[{key,label:"Product Applicant",field_type:"text"}]} as unknown as FormDefinition} data={{}} values={{}} onChange={()=>{}} />);
 expect(screen.queryByLabelText("Full Name")).not.toBeInTheDocument();
});

it("keeps the required name fallback when the product name field is hidden",()=>{
 render(<ApplicationProfileFields schema={{fields:[{key:"full_name",hidden:true,field_type:"text"}]} as unknown as FormDefinition} data={{}} values={{}} onChange={()=>{}} />);
 expect(screen.getByLabelText("Full Name")).toBeRequired();
});
