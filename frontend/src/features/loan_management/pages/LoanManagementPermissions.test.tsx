import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { LoanManagementLayout } from "./LoanManagementLayout";
import { LoanCaseListPage } from "./LoanCaseListPage";
import { PermissionLoadBoundary } from "@/features/access_control/components/PermissionLoadBoundary";
const mocks=vi.hoisted(()=>({permissions:vi.fn(),counts:vi.fn(),getCase:vi.fn()}));
vi.mock("@/features/auth/useAuth",()=>({useAuth:()=>({role:"employee",userId:"audit-employee"})}));
vi.mock("@/features/access_control/api",()=>({getMyPermissions:mocks.permissions}));
vi.mock("@/components/layout/useNavKeys",()=>({useNavKeys:()=>new Set(["loan_cases"])}));
vi.mock("@/features/loan_management/api",()=>({getLoanCaseCounts:mocks.counts,listLoanCases:vi.fn(),getLoanCase:mocks.getCase}));
vi.mock("@/components/pages/CaseListPage",()=>({CaseListPage:({onUpdate}:{onUpdate?:(row:{id:string})=>void})=><div><h1>Permitted loan records</h1>{onUpdate && <button onClick={()=>onUpdate?.({id:"assigned-case"})}>Update loan</button>}</div>}));
function mount(){const client=new QueryClient({defaultOptions:{queries:{retry:false}}});render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/loan-management"]}><Routes><Route path="/loan-management" element={<PermissionLoadBoundary><LoanManagementLayout/></PermissionLoadBoundary>}><Route path="cases" element={<LoanCaseListPage fixedStatus="new_customer"/>}/><Route path="credit-evaluation" element={<LoanCaseListPage fixedStatus="credit_evaluation"/>}/></Route></Routes></MemoryRouter></QueryClientProvider>);}
beforeEach(()=>{vi.clearAllMocks();mocks.counts.mockResolvedValue({});});
it("renders the existing parent View grant before stage catalogue installation",async()=>{
 mocks.permissions.mockResolvedValue({grants:{"loan_management:applications":["view"]},catalog:{"loan_management:applications":["view","edit"]}});mount();
 expect(await screen.findByRole("heading",{name:"Permitted loan records"})).toBeInTheDocument();expect(screen.queryByRole("button",{name:"Update loan"})).not.toBeInTheDocument();
});
it("opens the first permitted child tab and permits its Edit action",async()=>{
 mocks.permissions.mockResolvedValue({grants:{"loan_management:applications.credit_evaluation":["view","edit"]},catalog:{"loan_management:applications":["view","edit"],"loan_management:applications.new_customer":["view","edit"],"loan_management:applications.credit_evaluation":["view","edit"]}});mount();
 expect(await screen.findByRole("heading",{name:"Permitted loan records"})).toBeInTheDocument();expect(screen.getByRole("button",{name:"Update loan"})).toBeInTheDocument();expect(screen.queryByRole("link",{name:"Loan Cases"})).not.toBeInTheDocument();
});
it("shows a clear denied state for an employee without a View grant",async()=>{
 mocks.permissions.mockResolvedValue({grants:{},catalog:{"loan_management:applications":["view","edit"]}});mount();expect(await screen.findByRole("alert")).toHaveTextContent("You do not have permission");expect(screen.queryByRole("heading",{name:"Permitted loan records"})).not.toBeInTheDocument();
});
it("renders a retryable permission failure instead of blank content",async()=>{
 mocks.permissions.mockRejectedValue(new Error("Synthetic permission failure"));mount();expect(await screen.findByRole("alert")).toHaveTextContent("Synthetic permission failure");expect(screen.getByRole("button",{name:"Retry permissions"})).toBeInTheDocument();
});

it("shows an API authorization failure when opening a reassigned case",async()=>{
 mocks.permissions.mockResolvedValue({grants:{"loan_management:applications":["view","edit"]},catalog:{"loan_management:applications":["view","edit"]}});
 mocks.getCase.mockRejectedValue(new Error("This case is no longer assigned to you."));mount();
 fireEvent.click(await screen.findByRole("button",{name:"Update loan"}));
 expect(await screen.findByRole("alert")).toHaveTextContent("no longer assigned to you");
});
