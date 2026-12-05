"use client";
import { createContext, useContext } from "react";
import type { User } from "@/lib/types";

const AuthContext = createContext<User | null>(null);

export const AuthProvider = AuthContext.Provider;

export function useCurrentUser(): User {
  const user = useContext(AuthContext);
  if (!user) throw new Error("useCurrentUser fora do AppShell");
  return user;
}

export function useIsAdmin(): boolean {
  return useCurrentUser().role === "admin";
}
