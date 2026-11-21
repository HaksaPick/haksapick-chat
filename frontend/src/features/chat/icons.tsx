import type { ReactNode, SVGProps } from 'react';
type IconProps = SVGProps<SVGSVGElement> & { size?: number };
const base = (props: IconProps, children: ReactNode) => {
  const { size = 18, ...rest } = props;
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" {...rest}>{children}</svg>;
};
export const ArrowRight = (p: IconProps) => base(p, <path d="M5 12h14M12 5l7 7-7 7" />);
export const Check = (p: IconProps) => base(p, <path d="M20 6 9 17l-5-5" />);
export const CheckCircle2 = (p: IconProps) => base(p, <><circle cx="12" cy="12" r="10"/><path d="m8 12 2.5 2.5L16 9"/></>);
export const CircleHelp = (p: IconProps) => base(p, <><circle cx="12" cy="12" r="10"/><path d="M9 9a3 3 0 0 1 6 1c0 2-3 2-3 4M12 17h.01"/></>);
export const Info = (p: IconProps) => base(p, <><circle cx="12" cy="12" r="10"/><path d="M12 11v5M12 8h.01"/></>);
export const LoaderCircle = (p: IconProps) => base(p, <path d="M21 12a9 9 0 1 1-9-9"/>);
export const MessageSquareText = (p: IconProps) => base(p, <><path d="M21 15a4 4 0 0 1-4 4H8l-5 3V7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4z"/><path d="M8 10h8M8 14h5"/></>);
export const Pencil = (p: IconProps) => base(p, <path d="M12 20h9M16 4l4 4L9 19l-5 1 1-5z"/>);
export const RotateCcw = (p: IconProps) => base(p, <path d="M3 11a9 9 0 1 1 2.7 6.4M3 4v7h7"/>);
export const Send = (p: IconProps) => base(p, <path d="m22 2-7 20-4-9-9-4 20-7ZM11 13 22 2"/>);
export const ShieldCheck = (p: IconProps) => base(p, <><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/></>);
export const Sparkles = (p: IconProps) => base(p, <path d="m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3ZM19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16Z"/>);
export const X = (p: IconProps) => base(p, <path d="M18 6 6 18M6 6l12 12"/>);
