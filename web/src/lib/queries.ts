import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { User } from "./types";

export const queryKeys = {
  me: ["me"] as const,
};

export function useMe() {
  return useQuery({
    queryKey: queryKeys.me,
    queryFn: () => api<User>("/auth/me", { silent: true }),
    staleTime: 5 * 60_000,
    retry: false,
  });
}
