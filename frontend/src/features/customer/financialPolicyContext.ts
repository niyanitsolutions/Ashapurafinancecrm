import { createContext, useContext } from "react";

export interface Policy {show_approved_amount:boolean;show_disbursed_amount:boolean}
// Portal shells always provide fail-closed live policy. Staff views retain access.
export const FinancialPolicy=createContext<Policy|null>(null);
export function useFinancialPolicy(){return useContext(FinancialPolicy);}
