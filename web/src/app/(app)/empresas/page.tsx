import type { Metadata } from "next";
import { Suspense } from "react";
import { CompaniesPage } from "@/components/companies/companies-page";

export const metadata: Metadata = { title: "Empresas" };

export default function EmpresasRoute() {
  return (
    <Suspense fallback={null}>
      <CompaniesPage />
    </Suspense>
  );
}
