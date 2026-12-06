import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium transition-colors",
  {
    variants: {
      variant: {
        default: "bg-[#EEF0FC] text-[#4745B3] border border-[#5654C7]/20",
        neutral: "bg-[#F2EFE9] text-[#5C574F] border border-black/[0.06]",
        outline: "bg-white text-[#5C574F] border border-black/[0.08]",
        sage: "bg-[#E6F2EA] text-[#225B3A] border border-[#225B3A]/18",
        amber: "bg-[#FEF5E7] text-[#9A5B13] border border-[#9A5B13]/18",
        rose: "bg-[#FCEBEC] text-[#98323B] border border-[#98323B]/18",
      },
    },
    defaultVariants: {
      variant: "neutral",
    },
  }
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}
