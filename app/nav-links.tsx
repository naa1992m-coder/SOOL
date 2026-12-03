'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

const groups = [
  {
    label: 'العمل',
    links: [
      { href: '/', name: 'نظرة عامة' },
      { href: '/campaigns', name: 'الحملات' },
      { href: '/charities', name: 'الجمعيات والتفويضات' },
    ],
  },
  {
    label: 'الأدوات',
    links: [
      { href: '/tools/links', name: 'روابط التتبع' },
      { href: '/tools/keywords', name: 'الكلمات المفتاحية' },
    ],
  },
];

export function NavLinks() {
  const path = usePathname();
  const active = (href: string) => (href === '/' ? path === '/' : path === href || path.startsWith(href + '/'));
  return (
    <nav className="nav" aria-label="القائمة الرئيسية">
      {groups.map((g) => (
        <div key={g.label} style={{ display: 'contents' }}>
          <div className="nav-label">{g.label}</div>
          {g.links.map((l) => (
            <Link key={l.href} href={l.href} aria-current={active(l.href) ? 'page' : undefined}>
              {l.name}
            </Link>
          ))}
        </div>
      ))}
    </nav>
  );
}
