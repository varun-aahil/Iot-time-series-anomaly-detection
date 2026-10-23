import { createContext, useContext, type ReactNode } from "react";
import type { Me } from "@/api";

const Ctx = createContext<Me | null>(null);
export const MeProvider = ({ me, children }: { me: Me; children: ReactNode }) => (
  <Ctx.Provider value={me}>{children}</Ctx.Provider>
);
export const useMe = () => useContext(Ctx);
