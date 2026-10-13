import type { Metadata } from 'next';
import { AuthProvider } from '../components/auth';
import './globals.css';
export const metadata: Metadata = { title: { default: 'ProcurePlan Solar', template: '%s · ProcurePlan Solar' }, description: 'Project-first solar procurement, from brief to accepted delivery.' };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) { return <html lang="en"><body><a href="#main-content" className="skip-link">Skip to content</a><AuthProvider>{children}</AuthProvider></body></html>; }
