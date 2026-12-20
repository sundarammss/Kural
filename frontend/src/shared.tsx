import { useEffect, useRef, type ReactNode } from "react";
import { X, AudioLines, AlertCircle, Printer } from "lucide-react";
import { Button } from "./components/ui/button";
import { api } from "./lib/api";
import { useMutation } from "@tanstack/react-query";

export function Brand() {
  return (
    <div className="brand">
      <span>
        <AudioLines size={26} />
      </span>
      Kural
    </div>
  );
}
export function Problem({ error }: { error: Error | null }) {
  return error ? (
    <div role="alert">
      <AlertCircle size={18} />
      {error.message}
    </div>
  ) : null;
}
export function Modal({
  title,
  close,
  children,
  locked = false,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
  locked?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = ref.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        if (!locked) close();
      }}
    >
      <div className="row spread">
        <h2>{title}</h2>
        <button
          className="icon"
          aria-label="Close"
          disabled={locked}
          onClick={close}
        >
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}
export function Invoice({ id }: { id: string }) {
  const load = useMutation({
    mutationFn: () => api<string>("/bills/" + id + "/invoice"),
  });
  return (
    <>
      <Button
        variant="outline"
        onClick={() => load.mutate()}
        disabled={load.isPending}
      >
        <Printer />
        View receipt
      </Button>
      <Problem error={load.error} />
      {load.data && (
        <Modal title="Receipt" close={load.reset}>
          <iframe
            title="Printable receipt"
            sandbox="allow-scripts allow-modals"
            srcDoc={load.data}
          />
        </Modal>
      )}
    </>
  );
}
