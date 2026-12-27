"use client";

import { DownloadIcon } from "lucide-react";
import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { accountProblem, exportAccount, type AccountFile } from "@/lib/auth/account";

/** Saves from memory: the file never has an address that anyone else could open. */
function saveFile({ text, filename }: AccountFile) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export function DownloadData({ onSignedOut }: { onSignedOut: () => void }) {
  const busy = useRef(false);
  const [pending, setPending] = useState(false);
  const [saved, setSaved] = useState("");
  const [failure, setFailure] = useState("");

  async function download() {
    if (busy.current) return;
    busy.current = true;
    setPending(true);
    setSaved("");
    setFailure("");
    try {
      const file = await exportAccount();
      saveFile(file);
      setSaved(file.filename);
    } catch (error) {
      const problem = accountProblem(error);
      if (problem.kind === "signed-out") return onSignedOut();
      setFailure(`Your data was not downloaded. ${problem.message}`);
    } finally {
      busy.current = false;
      setPending(false);
    }
  }

  return (
    <div>
      {/* Not `disabled` while it works: that would drop the keyboard's place on the page. */}
      <Button variant="outline" size="lg" className="w-full sm:w-fit" aria-disabled={pending} onClick={() => void download()}>
        <DownloadIcon aria-hidden="true" />{pending ? "Preparing your file…" : "Download my data"}
      </Button>
      <p role="status" className={saved ? "mt-4 text-[15px] leading-[1.55] text-text" : "sr-only"}>
        {saved ? <>Your browser is saving <span className="font-semibold wrap-anywhere">{saved}</span>. It is private, so keep it somewhere safe.</> : ""}
      </p>
      {failure ? <p role="alert" className="mt-4 max-w-[560px] rounded-lg border border-warning/50 bg-warning/10 px-4 py-3 text-[15px] text-text">{failure}</p> : null}
    </div>
  );
}
