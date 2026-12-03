import { useEffect, useRef } from "react";

import { applyPatch } from "../../../core/actions";
import { Ic } from "../../../core/icons";
import { editorCanKeep } from "../../../data/markdown";
import { mutate } from "../../../data/store";
import type { Task } from "../../../data/types";

export function Rte({ t, desc, md }: { t: Task; desc: string; md?: string }) {
  const locked = md !== undefined && !editorCanKeep(md);
  const ref = useRef<HTMLDivElement>(null);
  const atFocus = useRef("");
  useEffect(() => {
    if (ref.current && document.activeElement !== ref.current && ref.current.innerHTML !== desc) ref.current.innerHTML = desc;
  }, [desc]);
  const cmd = (c: string) => {
    ref.current?.focus();
    if (c === "createLink") {
      const url = prompt("Link address");
      if (url) document.execCommand("createLink", false, url);
    } else if (c.startsWith("formatBlock:")) document.execCommand("formatBlock", false, c.split(":")[1]);
    else document.execCommand(c);
  };
  return (
    <div className="dsec">
      <div className="dsec-h">
        <h3 id="d-desc-l">Description</h3>
        {!locked && (
          <div className="rte-tb" role="toolbar" aria-label="Formatting" aria-controls="d-desc">
            {(
              [
                ["bold", "bold", "Bold"],
                ["italic", "italic", "Italic"],
                ["insertUnorderedList", "list", "Bulleted list"],
                ["insertOrderedList", "list-ordered", "Numbered list"],
                ["formatBlock:h4", "heading", "Heading"],
                ["createLink", "link", "Link"],
              ] as const
            ).map(([c, i, n]) => (
              <button key={c} className="ibtn ibtn-xs" data-tip={n} aria-label={n} onMouseDown={(e) => (e.preventDefault(), cmd(c))}>
                <Ic n={i} s={13} />
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="rte">
        <div
          ref={ref}
          className="rte-body"
          id="d-desc"
          contentEditable={!locked}
          suppressContentEditableWarning
          data-ph="Add a description…"
          role="textbox"
          aria-multiline="true"
          aria-labelledby="d-desc-l"
          onFocus={(e) => (atFocus.current = e.currentTarget.innerHTML)}
          onBlur={(e) => {
            const html = e.currentTarget.innerHTML;
            if (html !== atFocus.current) mutate(() => applyPatch(t, { desc: html }));
          }}
        />
        {locked && <div className="muted">This description has formatting the editor can't change here.</div>}
      </div>
    </div>
  );
}
