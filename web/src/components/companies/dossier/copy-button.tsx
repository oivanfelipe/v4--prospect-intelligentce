"use client";
import { useState } from "react";
import { Check, Copy } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";

export async function copyText(text: string, okMessage: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(okMessage);
  } catch {
    toast.error("Não foi possível copiar. Selecione o texto e use Ctrl+C.");
  }
}

export function CopyButton({ value, label, size = "sm" }: { value: string; label: string; size?: "sm" | "md" }) {
  const [done, setDone] = useState(false);
  return (
    <Button
      variant="secondary"
      size={size}
      onClick={async () => {
        await copyText(value, "Copiado para a área de transferência.");
        setDone(true);
        setTimeout(() => setDone(false), 1500);
      }}
    >
      {done ? <Check className="size-3.5" aria-hidden="true" /> : <Copy className="size-3.5" aria-hidden="true" />}
      {done ? "Copiado" : label}
    </Button>
  );
}
