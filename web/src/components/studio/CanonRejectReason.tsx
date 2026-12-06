"use client";

import React from "react";
import type { CanonRejectReason } from "@/lib/apiClient";

/** 回灌取消勾选 = 判为抽取误报（D35），必须选理由。不想要这段剧情应该去改正文，而不是在这里取消。 */
export function CanonRejectReasonSelect({
  value,
  onChange,
}: {
  value: CanonRejectReason | undefined;
  onChange: (v: CanonRejectReason) => void;
}) {
  return (
    <select
      value={value || "extract_error"}
      onClick={(e) => e.stopPropagation()}
      onChange={(e) => onChange(e.target.value as CanonRejectReason)}
      className="mt-1 rounded-md border border-black/10 bg-white px-1.5 py-0.5 text-[11px] text-[#5C574F]"
      title="取消入库的理由"
    >
      <option value="extract_error">抽错了（原文不是这个意思）</option>
      <option value="unimportant">不重要，不值得入库</option>
    </select>
  );
}
