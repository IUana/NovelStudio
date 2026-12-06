"use client";

import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-lg text-xs font-medium transition-all duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#5654C7]/30 disabled:pointer-events-none disabled:opacity-45 cursor-pointer",
  {
    variants: {
      variant: {
        default:
          "bg-[#5654C7] text-white shadow-[0_1px_2px_rgba(38,35,30,0.12)] hover:bg-[#4745B3]",
        secondary:
          "bg-[#F2EFE9] text-[#3B3730] hover:bg-[#E8E4DC] border border-black/[0.06]",
        outline:
          "bg-white text-[#3B3730] border border-black/[0.09] shadow-[0_1px_2px_rgba(38,35,30,0.03)] hover:bg-[#FAF9F6]",
        ghost:
          "text-[#5C574F] hover:bg-black/[0.045] hover:text-[#26231E]",
        sage:
          "bg-[#E6F2EA] text-[#225B3A] border border-[#225B3A]/20 hover:bg-[#D8EBDF]",
        rose:
          "bg-[#FCEBEC] text-[#98323B] border border-[#98323B]/20 hover:bg-[#F9DCDF]",
      },
      size: {
        default: "h-8 px-3 py-1.5",
        sm: "h-7 rounded-md px-2.5 text-[11px]",
        xs: "h-6 rounded-md px-2 text-[11px]",
        lg: "h-9 rounded-xl px-4 text-sm",
        icon: "h-7 w-7 rounded-lg",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, ...props }, ref) => (
    <button
      ref={ref}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
);
Button.displayName = "Button";
