import type { Metadata } from "next";
import { PageHeader } from "@/components/ui/page-header";
import { DuplicatesReview } from "@/components/companies/duplicates-review";

export const metadata: Metadata = { title: "Duplicidades" };

export default function DuplicidadesPage() {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader title="Duplicidades" description="Pares de empresas que podem ser a mesma. Mescle quando for a mesma empresa; marque como distintas caso contrário." />
      <div className="mx-auto w-full max-w-[1100px] p-6">
        <DuplicatesReview />
      </div>
    </div>
  );
}
