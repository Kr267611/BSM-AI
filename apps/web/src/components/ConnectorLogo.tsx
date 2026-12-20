import {
  Boxes,
  Building2,
  FilePen,
  FileText,
  FolderOpen,
  Link2,
  Monitor,
  Plug,
  Smartphone,
  Workflow,
  type LucideIcon,
} from "lucide-react";

/** Our own connectors: an icon on a tile. Brand connectors get their own coloured mark below. */
const ICONS: Record<string, LucideIcon> = {
  warehouse: Boxes,
  docs: FileText,
  drive_edit: FilePen,
  computer: Monitor,
  phone: Smartphone,
  pc: Monitor,
  database: Building2,
  file_export: FolderOpen,
  rest_api: Link2,
  n8n: Workflow,
};

function Drive() {
  return (
    <svg viewBox="0 0 87.3 78">
      <path d="m6.6 66.85 3.85 6.65c.8 1.4 1.95 2.5 3.3 3.3l13.75-23.8h-27.5c0 1.55.4 3.1 1.2 4.5z" fill="#0066da" />
      <path d="m43.65 25-13.75-23.8c-1.35.8-2.5 1.9-3.3 3.3l-25.4 44a9.06 9.06 0 0 0 -1.2 4.5h27.5z" fill="#00ac47" />
      <path d="m73.55 76.8c1.35-.8 2.5-1.9 3.3-3.3l1.6-2.75 7.65-13.25c.8-1.4 1.2-2.95 1.2-4.5h-27.502l5.852 11.5z" fill="#ea4335" />
      <path d="m43.65 25 13.75-23.8c-1.35-.8-2.9-1.2-4.5-1.2h-18.5c-1.6 0-3.15.45-4.5 1.2z" fill="#00832d" />
      <path d="m59.8 53h-32.3l-13.75 23.8c1.35.8 2.9 1.2 4.5 1.2h50.8c1.6 0 3.15-.45 4.5-1.2z" fill="#2684fc" />
      <path d="m73.4 26.5-12.7-22c-.8-1.4-1.95-2.5-3.3-3.3l-13.75 23.8 16.15 28h27.45c0-1.55-.4-3.1-1.2-4.5z" fill="#ffba00" />
    </svg>
  );
}

function Sheets() {
  return (
    <svg viewBox="0 0 48 66">
      <path d="M29 0H4.5A4.5 4.5 0 0 0 0 4.5v57A4.5 4.5 0 0 0 4.5 66h39a4.5 4.5 0 0 0 4.5-4.5V19z" fill="#0f9d58" />
      <path d="M29 0v14.5a4.5 4.5 0 0 0 4.5 4.5H48z" fill="#87ceac" />
      <path d="M11 31h26v20H11zm3 3v5h8.5v-5zm11.5 0v5H34v-5zM14 42v6h8.5v-6zm11.5 0v6H34v-6z" fill="#fff" fillRule="evenodd" />
    </svg>
  );
}

function Chrome() {
  return (
    <svg viewBox="0 0 48 48">
      <path d="M24 24 6.68 14A20 20 0 0 1 41.32 14z" fill="#db4437" />
      <path d="M24 24 41.32 14A20 20 0 0 1 24 44z" fill="#f4b400" />
      <path d="M24 24 24 44A20 20 0 0 1 6.68 14z" fill="#0f9d58" />
      <circle cx="24" cy="24" r="9.5" fill="#fff" />
      <circle cx="24" cy="24" r="7.5" fill="#4285f4" />
    </svg>
  );
}

function WhatsApp() {
  return (
    <svg viewBox="0 0 48 48">
      <path d="M6 43 9 32l8 8z" fill="#25d366" />
      <circle cx="24" cy="23" r="19" fill="#25d366" />
      <path
        d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"
        transform="translate(12 11)"
        fill="#fff"
      />
    </svg>
  );
}

function Gmail() {
  return (
    <svg viewBox="0 0 48 36">
      <path d="M3.27 36H11V17.27L0 9v23.73A3.27 3.27 0 0 0 3.27 36z" fill="#4285f4" />
      <path d="M37 36h7.73A3.27 3.27 0 0 0 48 32.73V9l-11 8.27z" fill="#34a853" />
      <path d="M37 3v14.27L48 9V4.64C48 .59 43.38-1.72 40.15.71z" fill="#fbbc04" />
      <path d="M11 17.27V3l13 9.75L37 3v14.27l-13 9.75z" fill="#ea4335" />
      <path d="M0 4.64V9l11 8.27V3L7.85.71C4.62-1.72 0 .59 0 4.64z" fill="#c5221f" />
    </svg>
  );
}

const BRANDS: Record<string, () => React.ReactElement> = {
  gdrive: Drive,
  gsheets: Sheets,
  chrome: Chrome,
  whatsapp: WhatsApp,
  gmail: Gmail,
};

/** A connector's logo: the brand's own mark, or our icon on a tile. Decorative: the name is always beside it. */
export function ConnectorLogo({ logo, size = 36 }: { logo: string; size?: number }) {
  const Brand = BRANDS[logo];
  if (Brand) {
    return (
      <span aria-hidden className="grid flex-none place-items-center" style={{ width: size, height: size }}>
        <span className="block [&>svg]:size-full" style={{ width: Math.round(size * 0.72), height: Math.round(size * 0.72) }}>
          <Brand />
        </span>
      </span>
    );
  }
  const Icon = ICONS[logo] ?? Plug;
  return (
    <span
      aria-hidden
      className="grid flex-none place-items-center rounded-lg bg-paper text-ink-2"
      style={{ width: size, height: size }}
    >
      <Icon size={Math.round(size * 0.5)} />
    </span>
  );
}
