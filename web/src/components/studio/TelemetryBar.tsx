"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronRight, Cpu } from "lucide-react";
import { cn } from "@/lib/utils";

interface TelemetryDetailItem {
  label: string;
  value: string;
}

interface TelemetryBarProps {
  summary: string;
  details?: TelemetryDetailItem[];
  className?: string;
}

/**
 * Sudowrite-inspired restrained engineering telemetry:
 * Collapsed as a single muted monospace line by default; click to expand structured details.
 */
export function TelemetryBar({ summary, details = [], className }: TelemetryBarProps) {
  const [open, setOpen] = useState(false);

  return (
    <div
      className={cn(
        "rounded-lg border border-black/[0.05] bg-[#F5F3EE]/80 px-2.5 py-1 text-[11px] font-mono text-[#8A8479] transition-colors",
        details.length > 0 && "cursor-pointer hover:bg-[#EFECE5] hover:text-[#5C574F]",
        className
      )}
      onClick={() => details.length > 0 && setOpen((v) => !v)}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 truncate">
          <Cpu className="h-3 w-3 shrink-0 opacity-65" />
          <span className="truncate">{summary}</span>
        </div>
        {details.length > 0 && (
          <span className="inline-flex items-center gap-0.5 text-[10px] opacity-70 shrink-0">
            {open ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
            <span>{open ? "收起遥测" : "展开"}</span>
          </span>
        )}
      </div>

      {open && details.length > 0 && (
        <div
          className="mt-1.5 grid grid-cols-2 gap-x-4 gap-y-1 border-t border-black/[0.06] pt-1.5 text-[10.5px] text-[#69635A]"
          onClick={(e) => e.stopPropagation()}
        >
          {details.map((item, idx) => (
            <div key={idx} className="flex items-baseline justify-between gap-2 truncate">
              <span className="text-[#948E83]">{item.label}</span>
              <span className="truncate font-medium text-[#4A453E]">{item.value}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
