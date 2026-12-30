# دليل بناء ك3 من الكود المصدري

هذا الدليل لمن يريد بناء ملف التثبيت `AIK3-Setup-<الإصدار>.exe` بنفسه، أو تعديل التطبيق وتطويره.
الكود مفتوح المصدر برخصة MIT (انظر ملف `LICENSE`)، وحقوق النشر محفوظة باسم **ناصر مشيخي**.

## 1) الطريقة الأسهل: البناء التلقائي على GitHub
1. انسخ المستودع إلى حسابك (Fork).
2. من تبويب **Actions** شغّل «Build and test Windows installer» (زر *Run workflow*).
3. تبني الخطوات تلقائيًا:
   - محرك الذكاء الاصطناعي `llama-server.exe` من llama.cpp.
   - محرك التعرف على الكلام `whisper-cli.exe` من whisper.cpp.
   - محرك استخراج النص Tesseract مع البيانات العربية.
   - ملف التثبيت الكامل والنسخة الخفيفة.
4. بعدها تختبر الخطوات المثبّت على ويندوز حقيقي، ثم تنشر الملفين في صفحة **Releases**.

## 2) البناء اليدوي على Linux (Ubuntu 24.04)
```bash
sudo apt-get install -y nsis mingw-w64 cmake unzip git python3-pip
```

1. **محرك الذكاء الاصطناعي:**
   ```bash
   git clone https://github.com/ggml-org/llama.cpp llama
   installer/build-engine.sh llama "$PWD/engine/bin"
   ```
2. **محرك الكلام:**
   ```bash
   git clone --branch v1.9.4 https://github.com/ggml-org/whisper.cpp whisper
   installer/build-whisper.sh whisper "$PWD/whisper-out/bin"
   ```
3. **Python والحزم والنموذج:**
   ```bash
   mkdir -p dl wheels model
   curl -L -o dl/python.nupkg https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg
   pip download --no-deps --only-binary=:all: --platform win_amd64 --python-version 3.12 \
     --implementation cp --abi cp312 --abi abi3 --abi none -d wheels \
     pymupdf python-docx python-pptx openpyxl pillow arabic-reshaper python-bidi lxml \
     typing_extensions XlsxWriter et-xmlfile cryptography cffi pycparser
   curl -L -o model/Qwen3.5-2B-Q4_K_M.gguf https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/main/Qwen3.5-2B-Q4_K_M.gguf
   curl -L -o model/ggml-small-q5_1.bin https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small-q5_1.bin
   ```
4. **Tesseract (اختياري، لاستخراج النص من الصور):**
   - انسخ من جهاز ويندوز ثبّت عليه Tesseract (إصدار UB Mannheim) الملف `tesseract.exe` وكل ملفات `*.dll` من `C:\Program Files\Tesseract-OCR` إلى مجلد واحد.
   - ضع في مجلد `tessdata` داخله الملفات `ara.traineddata` و`eng.traineddata` و`osd.traineddata` من مستودع `tesseract-ocr/tessdata_best`.
   - إن لم تفعل هذه الخطوة يعتمد التطبيق على محرك ويندوز للتعرف على النص.
5. **إنشاء ملف التثبيت:**
   ```bash
   PY_NUPKG=$PWD/dl/python.nupkg WHEELS=$PWD/wheels ENGINE=$PWD/engine/bin \
   MODEL=$PWD/model/Qwen3.5-2B-Q4_K_M.gguf WHISPER=$PWD/whisper-out/bin \
   WHISPER_MODEL=$PWD/model/ggml-small-q5_1.bin TESSERACT=$PWD/tesseract \
   OUT=$PWD/aik3-build/out installer/build.sh
   ```
   - الناتج هو `aik3-build/out/AIK3-Setup-<الإصدار>.exe`.
   - مع `WHISPER_MODEL=none` تُنتج النسخة الخفيفة `AIK3-Setup-Lite-<الإصدار>.exe`.

## 3) التشغيل للتطوير (دون مثبّت)
```bash
pip install pymupdf python-docx python-pptx openpyxl pillow arabic-reshaper python-bidi cryptography
AIK3_ALLOW_NETWORK=1 AIK3_ENGINE=/path/llama-server AIK3_MODEL=/path/model.gguf \
  python3 app/app.py --no-window --port 8765
```
- افتح `http://127.0.0.1:8765` في المتصفح.
- `AIK3_ALLOW_NETWORK=1` يتجاوز حظر الشبكة أثناء التطوير فقط. لا تستخدمه في نسخ العمل.

**الاختبار الشامل:**
```bash
python3 tests/api_smoke.py http://127.0.0.1:8765
```

**متغيرات مفيدة:**

| المتغير | الغرض |
|---|---|
| `AIK3_DATA` | مجلد البيانات |
| `AIK3_OUTPUT` | مجلد الملفات المُنشأة |
| `AIK3_TESSERACT` | مسار `tesseract` |
| `AIK3_WHISPER` | مسار `whisper-cli` |
| `AIK3_WHISPER_MODEL` | مسار نموذج الكلام |

## 4) بنية المشروع
| المسار | المحتوى |
|---|---|
| `app/app.py` | المشغّل: الخادم المحلي + المحرك + نافذة التطبيق |
| `app/aik3/server.py` | كل واجهات API (المسارات `@route`) |
| `app/aik3/security.py` | القفل، المستخدمون والصلاحيات، سجل العمليات، إخفاء البيانات |
| `app/aik3/ocr.py` | استخراج النص من الصور وملفات PDF الممسوحة |
| `app/aik3/reports.py` | التقارير والإحصائيات (وورد وPDF) |
| `app/aik3/transfer.py` | حزمة النقل بملف واحد |
| `app/aik3/backup.py` | النسخ الاحتياطي المشفّر (AES-256-GCM) |
| `app/aik3/netguard.py` | منع التشغيل أثناء الاتصال بالشبكة |
| `app/web/` | الواجهة العربية (HTML/JS/CSS) |
| `installer/` | NSIS وسكربتات PowerShell للتحقق والعزل بجدار ويندوز |
| `tests/` | الاختبار الشامل |

## 5) قواعد يجب الحفاظ عليها عند التطوير
- لا يتصل التطبيق بأي خدمة خارجية. كل المعالجة محلية.
- لا تُضف إلى المستودع أي بيانات حقيقية: أسماء، أرقام عسكرية، أرقام هوية، معاملات، أو شعارات رسمية. استخدم بيانات وهمية للاختبار.
- أي برنامج تنفيذي جديد يُضاف إلى `runtime` يجب إدراجه في قواعد جدار ويندوز. القواعد في `Get-AIK3FirewallRules` داخل `installer/Install-Core.ps1`.
- اذكر أي مكوّن خارجي جديد مع رخصته في `installer/THIRD_PARTY.txt`.
