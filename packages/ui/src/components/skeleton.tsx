import { cn } from "@dotrix/ui/lib/utils";

function Skeleton({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="skeleton" className={cn("sk rounded-md motion-reduce:animate-none", className)} {...props} />;
}

export { Skeleton };
