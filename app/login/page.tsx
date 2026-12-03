import type { Metadata } from 'next';
import { LoginForm } from './login-form';

export const metadata: Metadata = { title: 'تسجيل الدخول' };

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ next?: string }> }) {
  const { next } = await searchParams;
  return (
    <div className="auth-wrap">
      <div className="card auth-card">
        <div className="brand" style={{ padding: '0 0 8px' }}>
          <span className="brand-mark" aria-hidden>♥</span>
          أثر
        </div>
        <p className="muted">مكتب المسوّق لحملات التبرع للجمعيات الخيرية</p>
        <LoginForm next={next} />
      </div>
    </div>
  );
}
