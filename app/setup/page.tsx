export default function SetupPage() {
  return (
    <div className="auth-wrap">
      <div className="card auth-card">
        <h1>إعداد النظام</h1>
        <p>لم تُضبط متغيرات Supabase بعد. أضف المتغيرين التاليين في إعدادات المشروع على Vercel ثم أعد النشر:</p>
        <div className="code">NEXT_PUBLIC_SUPABASE_URL{'\n'}NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY</div>
      </div>
    </div>
  );
}
