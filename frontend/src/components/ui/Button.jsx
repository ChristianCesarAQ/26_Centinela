// Botón genérico.
// variant: "default" | "primary"   size: "md" | "sm"
const variants = {
  default: "border border-line bg-surface hover:bg-surface-2",
  primary: "border border-accent bg-accent text-surface hover:brightness-110",
};

const sizes = {
  md: "px-3.5 py-2",
  sm: "px-2.5 py-1 text-sm",
};

export function Button({ variant = "default", size = "md", className = "", ...props }) {
  return (
    <button
      type="button"
      className={`cursor-pointer rounded-md font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${variants[variant]} ${sizes[size]} ${className}`}
      {...props}
    />
  );
}