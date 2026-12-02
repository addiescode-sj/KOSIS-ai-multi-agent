import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"
import { Slot } from "radix-ui"

// focus-visible:outline-solid (T3-78): Tailwind v4 outline-none sets --tw-outline-style: none, which outline-2 reuses,
// so without it the focus ring never showed (same in ui/chip).
const buttonVariants = cva(
  "inline-flex shrink-0 cursor-pointer items-center justify-center gap-2 rounded-lg font-medium whitespace-nowrap transition-[color,background-color,border-color,box-shadow] outline-none focus-visible:outline-2 focus-visible:outline-solid focus-visible:outline-offset-2 focus-visible:outline-brand-fg disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      // Prototype variants (T3-11)
      variant: {
        default: "bg-linear-to-b from-brand-600 to-brand-700 text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.18),0_4px_12px_rgba(34,87,232,0.25)] hover:shadow-glow-sm active:from-brand-700",
        secondary: "border border-line bg-surface text-ink hover:border-brand-fg hover:shadow-glow-sm",
        ghost: "text-sub hover:bg-brand-50 hover:text-ink",
        destructive: "bg-danger-fill text-white hover:bg-danger-fill-hover",
        "destructive-outline": "border border-danger/40 bg-surface text-danger hover:bg-danger-wash",
        link: "text-brand-fg underline-offset-4 hover:underline",
      },
      size: {
        sm: "h-8 px-3 text-[13px]",
        default: "h-10 px-4 text-sm",
        lg: "h-11 px-5 text-[15px]",
        icon: "size-10 rounded-xl",
        "icon-sm": "size-8",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
)

function Button({
  className,
  variant = "default",
  size = "default",
  asChild = false,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & {
    asChild?: boolean
  }) {
  const Comp = asChild ? Slot.Root : "button"

  return (
    <Comp
      data-slot="button"
      data-variant={variant}
      data-size={size}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Button, buttonVariants }
