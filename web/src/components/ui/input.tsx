import { forwardRef, useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

const control =
  "w-full rounded-md border border-gray-300 bg-white text-gray-900 placeholder:text-gray-500 " +
  "focus-visible:border-gray-900 disabled:bg-gray-50 disabled:text-gray-500 aria-[invalid=true]:border-danger";

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input(
  { className, ...rest },
  ref,
) {
  return <input ref={ref} className={cn(control, "h-8 px-2.5 text-[13px]", className)} {...rest} />;
});

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(function Textarea(
  { className, ...rest },
  ref,
) {
  return <textarea ref={ref} className={cn(control, "min-h-20 px-2.5 py-2 text-[13px] leading-5", className)} {...rest} />;
});

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  options: { value: string; label: string }[];
  placeholder?: string;
}

/** Select nativo estilizado: acessível por teclado e leitor de tela sem dependências. */
export const Select = forwardRef<HTMLSelectElement, SelectProps>(function Select(
  { options, placeholder, className, ...rest },
  ref,
) {
  return (
    <div className={cn("relative", className)}>
      <select ref={ref} className={cn(control, "h-8 appearance-none pr-8 pl-2.5 text-[13px]")} {...rest}>
        {placeholder !== undefined && <option value="">{placeholder}</option>}
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
      <ChevronDown className="pointer-events-none absolute top-1/2 right-2.5 size-3.5 -translate-y-1/2 text-gray-500" aria-hidden="true" />
    </div>
  );
});

export interface FieldProps {
  label: string;
  htmlFor?: string;
  hint?: string;
  error?: string;
  required?: boolean;
  className?: string;
  children: ReactNode | ((id: string) => ReactNode);
}

/** Rótulo + controle + dica/erro. Passe uma função para receber o id gerado. */
export function Field({ label, hint, error, required, className, children, htmlFor }: FieldProps) {
  const autoId = useId();
  const id = htmlFor ?? autoId;
  const control = typeof children === "function" ? children(id) : children;
  return (
    <div className={cn("flex flex-col gap-1", className)}>
      <label htmlFor={id} className="text-[12.5px] font-medium text-gray-700">
        {label}
        {required && <span className="ml-0.5 text-v4-red-dark" aria-hidden="true">*</span>}
      </label>
      {control}
      {error ? (
        <p role="alert" className="text-[12px] text-danger-ink">
          {error}
        </p>
      ) : hint ? (
        <p className="text-[12px] text-muted">{hint}</p>
      ) : null}
    </div>
  );
}
