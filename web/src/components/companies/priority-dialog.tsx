"use client";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Priority } from "@/lib/types";
import { priorityLabel } from "@/lib/labels";
import { Dialog } from "@/components/ui/overlay";
import { Button } from "@/components/ui/button";
import { Field, Select, Textarea } from "@/components/ui/input";

/** Prioridade manual: registrada em auditoria no backend. */
export function PriorityDialog({
  open,
  onClose,
  companyId,
  companyName,
  current,
}: {
  open: boolean;
  onClose: () => void;
  companyId: string;
  companyName: string;
  current: Priority | null;
}) {
  const [value, setValue] = useState<Priority>(current ?? "B");
  const [reason, setReason] = useState("");
  const qc = useQueryClient();
  const save = useMutation({
    mutationFn: () => api(`/companies/${companyId}/priority`, { method: "POST", body: { priority: value, reason: reason.trim() || null } }),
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
      description={<>Empresa: <span className="font-medium">{companyName}</span>. A prioridade manual fica registrada na auditoria.</>}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancelar
          </Button>
          <Button variant="primary" loading={save.isPending} onClick={() => save.mutate()}>
            Salvar prioridade
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label="Prioridade" required>
          {(id) => (
            <Select
              id={id}
              value={value}
              onChange={(e) => setValue(e.target.value as Priority)}
              options={(["A", "B", "C", "D"] as Priority[]).map((p) => ({ value: p, label: priorityLabel[p] }))}
            />
          )}
        </Field>
        <Field label="Motivo" hint="Opcional. Ex.: indicação de diretor comercial.">
          {(id) => <Textarea id={id} rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />}
        </Field>
      </div>
    </Dialog>
  );
}
