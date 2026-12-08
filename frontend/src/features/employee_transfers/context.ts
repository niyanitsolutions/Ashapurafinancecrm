import { createContext } from "react";
import type { Eligible, Ref } from "./api";
export const TransferContext = createContext<{
    register: (record: Ref) => (() => void);
    eligible: Record<string, Eligible>;
    selected: Set<string>;
    toggle: (key: string) => void;
    open: (records: Ref[]) => void;
}>({ register: () => () => { }, eligible: {}, selected: new Set(), toggle: () => { }, open: () => { } });
