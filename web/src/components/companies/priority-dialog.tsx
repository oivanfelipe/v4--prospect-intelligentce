"use client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Dialog } from "@/components/ui/overlay";
import { Button } from "@/components/ui/button";

/**
 * Prioridade manual = aumento da prioridade de processamento (o backend não aceita nível A–D;
 * a faixa A–D é calculada pelo score). Registrada em auditoria.
 */
export function PriorityDialog({
  open,
  onClose,
  companyId,
  companyName,
}: {
  open: boolean;
  onClose: () => void;
  companyId: string;
  companyName: string;
}) {
  const qc = useQueryClient();
  const save = useMutation({
    mutationFn: () => api(`/companies/${companyId}/priority`, { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["companies"] });
      qc.invalidateQueries({ queryKey: ["company", companyId] });
      onClose();
    },
  });
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Solicitar prioridade"
      description={
        <>
          Empresa: <span className="font-medium">{companyName}</span>. A solicitação aumenta a prioridade de processamento desta empresa e fica registrada na auditoria.
        </>
      }
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancelar
          </Button>
          <Button variant="primary" loading={save.isPending} onClick={() => save.mutate()}>
            Aumentar prioridade
          </Button>
        </>
      }
    >
      <p className="text-[13px] text-gray-800">A faixa de prioridade A–D continua sendo calculada pelo score; esta ação só antecipa o processamento.</p>
    </Dialog>
  );
}
