import { useId } from "react";

/** Original identity: interconnected settlements around one shared world. */
export function BrandMark({className=""}:{className?:string}) {
  const id = useId().replaceAll(":", "");
  return <svg className={className} viewBox="0 0 48 48" width="48" height="48" aria-hidden="true" fill="none">
    <defs><linearGradient id={id} x1="5" y1="6" x2="44" y2="42" gradientUnits="userSpaceOnUse"><stop stopColor="#B7E0C4"/><stop offset="1" stopColor="#D9BD83"/></linearGradient></defs>
    <rect x="1" y="1" width="46" height="46" rx="13" fill="#192E2B" stroke="#688276"/>
    <path d="M24 7 39 15.7v17.1L24 41 9 32.8V15.7L24 7Z" stroke={`url(#${id})`} strokeWidth="1.7" strokeLinejoin="round"/>
    <path d="M24 7v17m15-8.3L24 24 9 15.7M24 24v17m0-17L9 32.8m15-8.8 15 8.8" stroke={`url(#${id})`} strokeWidth="1.45" strokeLinecap="round" strokeLinejoin="round"/>
    <circle cx="24" cy="24" r="4.2" fill="#DCC28E" stroke="#192E2B" strokeWidth="1.5"/>
    <circle cx="24" cy="7" r="2.7" fill="#B7E0C4"/><circle cx="9" cy="32.8" r="2.7" fill="#B7E0C4"/><circle cx="39" cy="32.8" r="2.7" fill="#DCC28E"/>
  </svg>;
}
