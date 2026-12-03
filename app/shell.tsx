import Link from 'next/link';
import { NavLinks } from './nav-links';

export function Shell({ email, children }: { email?: string | null; children: React.ReactNode }) {
  return (
    <div className="app">
      <aside className="side">
        <Link href="/" className="brand">
          <span className="brand-mark" aria-hidden>♥</span>
          أثر
        </Link>
        <NavLinks />
        <div className="side-foot">
          <div className="ltr small" style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{email}</div>
          <form action="/auth/signout" method="post">
            <button className="btn btn-ghost btn-sm" style={{ marginTop: 8 }}>تسجيل الخروج</button>
          </form>
        </div>
      </aside>
      <main className="main">{children}</main>
    </div>
  );
}
