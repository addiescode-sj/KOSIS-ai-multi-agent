import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"
import { Slot } from "radix-ui"

const badgeVariants = cva(
  "inline-flex h-6 w-fit shrink-0 items-center justify-center gap-1 rounded-md px-2 text-xs font-medium whitespace-nowrap [&>svg]:pointer-events-none [&>svg]:size-3",
  {
    variants: {
      // Prototype tones (T3-11)
      variant: {
        gray: "bg-surface-2 text-sub",
        blue: "bg-brand-50 text-accent-fg",
        green: "bg-success-wash text-success",
        amber: "bg-warning-wash text-warning",
        red: "bg-danger-wash text-danger",
      },
    },
    defaultVariants: {
      variant: "gray",
    },
  }
)

function Badge({
  className,
  variant = "gray",
  asChild = false,
  ...props
}: React.ComponentProps<"span"> &
  VariantProps<typeof badgeVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : "span"

  return (
    <Comp
      data-slot="badge"
      data-variant={variant}
      className={cn(badgeVariants({ variant }), className)}
      {...props}
    />
  )
}

export { Badge, badgeVariants }
