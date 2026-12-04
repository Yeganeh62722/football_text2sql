# فوتبال‌نما — Text-to-SQL روی دیتابیس لیگ برتر ایران

این پروژه، تمرین درس AI-Native Systems Design است. کاربر به فارسی یا انگلیسی سؤال می‌پرسد؛ سامانه intent را مشخص می‌کند، SQL تولید می‌کند، آن را اعتبارسنجی و dry-run می‌کند و سپس فقط روی `football.db` با دسترسی read-only اجرا می‌کند. پاسخ همیشه همراه با SQL، جدول داده‌های بازگشتی و trace توضیح‌پذیری نمایش داده می‌شود.

## ساختار پروژه

```text
football_text2sql_solution/
├── app.py
├── engine.py
├── data/
│   ├── football.db
│   ├── schema.sql
│   ├── semantic_model.md
│   └── eval_questions.json
├── templates/index.html
├── static/
│   ├── styles.css
│   └── app.js
├── scripts/
│   ├── evaluate.py
│   └── capture_traces.py
├── tests/test_engine.py
├── requirements.txt
├── Dockerfile
├── Procfile
└── .env.example
```

## اجرای محلی

Python 3.10 یا بالاتر لازم است.

```bash
python -m venv .venv
```

Windows:

```powershell
.venv\Scripts\activate
```

Linux / macOS:

```bash
source .venv/bin/activate
```

سپس:

```bash
pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 8000
```

آدرس محلی:

```text
http://127.0.0.1:8000
```

وضعیت سرویس:

```text
http://127.0.0.1:8000/health
```

## اتصال مدل زبانی (ضروری برای پرسش‌های داده‌محور)

برنامه برای تبدیل پرسش‌های داده‌محور به SQL به یک مدل زبانی نیاز دارد و از APIهای سازگار با OpenAI Chat Completions پشتیبانی می‌کند. کلید فقط باید در محیط سرور تنظیم شود؛ هیچ کلیدی در کد یا مرورگر قرار نمی‌گیرد. درخواست‌های نوشتن، خارج از محدوده و مبهم پیش از تماس با مدل به‌صورت محلی مدیریت می‌شوند.

در این پروژه Base URL به‌صورت پیش‌فرض روی API سازگار با OpenAI گپ‌جی‌پی‌تی تنظیم شده است. برای فعال‌سازی، فایل نمونه را کپی کنید و کلید خودتان را فقط در فایل محلی `.env` قرار دهید:

```powershell
Copy-Item .env.example .env
```

سپس مقدار `LLM_API_KEY` را در `.env` پر کنید. تنظیم پیش‌فرض:

```text
LLM_BASE_URL=https://api.gapgpt.app/v1
LLM_MODEL=gpt-4o-mini
LLM_REVIEW_ENABLED=0
```

در Hamravesh همین متغیرها را از بخش Environment Variables سرویس تنظیم کنید؛ فایل `.env` یا کلید API را داخل ZIP یا مخزن عمومی قرار ندهید. برای استفاده از سرویس‌دهندهٔ دیگری، فقط Base URL و Model را عوض کنید.

در نسخهٔ deployشده، مدل زبانی SQL را می‌نویسد. فایل `semantic_model.md` و ساختار schema در prompt مدل قرار می‌گیرند؛ فایل ارزیابی و `gold_sql` هرگز به prompt مدل داده نمی‌شوند. اگر مدل تنظیم نشده باشد یا در دسترس نباشد، برنامه به‌جای حدس‌زدن SQL، درخواست را با خطای تنظیمات متوقف می‌کند. هیچ SQL آماده‌ای برای پرسش‌های benchmark در برنامه hard-code نشده است.

## معماری و کنترل‌های ایمنی

Pipeline:

```text
Question
  → Safety gate
  → Semantic model + SQL generation by LLM
  → Independent LLM review of joins, grouping, fields, filters and row limits
  → One of four allowed actions
  → SQL validation
  → EXPLAIN QUERY PLAN dry-run
  → If needed: one bounded repair, then validation + dry-run again
  → SQLite read-only execution
  → Result rows + answer + trace
```

چهار action مجاز:

- `answer_from_query`
- `ask_clarifying_question`
- `refuse_write`
- `refuse_out_of_scope`

کنترل‌های سمت سرور:

1. فقط یک statement از نوع `SELECT` یا `WITH ... SELECT` پذیرفته می‌شود.
2. دستورهای تغییردهنده، چند statement و دستورات مدیریتی رد می‌شوند.
3. SQLite با URI از نوع `mode=ro` باز می‌شود و `query_only` نیز فعال است.
4. authorizer داخلی SQLite فقط خواندن جدول‌ها و viewهای همین دیتابیس را مجاز می‌کند.
5. `EXPLAIN QUERY PLAN` پیش از اجرای اصلی انجام می‌شود.
6. خروجی به ۲۰۰ ردیف و زمان اجرای query محدود است.
7. مرحلهٔ ساخت پاسخ فقط از ردیف‌های برگشتی استفاده می‌کند؛ اگر نتیجه خالی باشد، سامانه صریحاً اعلام می‌کند.
8. رد درخواست‌های نوشتن و خارج از محدوده بدون اجرای SQL انجام می‌شود.
9. پس از تولید اولیه، یک مرحلهٔ بازبینی مستقل، SQL را از نظر معنایی با semantic model و schema تطبیق می‌دهد.
10. اگر SQLite خطای ساختاری یا ستونی گزارش کند، حداکثر یک بار تلاش اصلاح SQL انجام می‌شود؛ هیچ ردیف موردانتظار یا SQL طلایی به این مرحله داده نمی‌شود.

## اجرای تست‌ها

ابتدا فایل `.env` را بسازید و `LLM_API_KEY` را تنظیم کنید. سپس سرور را اجرا کنید:

```bash
uvicorn app:app --host 0.0.0.0 --port 8000
```

اجرای unit testهای محلی:

```bash
python -m unittest tests/test_engine.py -v
```

اجرای ۱۷ پرسش ارزیابی از طریق endpoint سیستم:

```bash
python scripts/evaluate.py --base-url http://127.0.0.1:8000
```

برای ذخیرهٔ ارزیابی با متن سؤال انگلیسی:

```bash
python scripts/evaluate.py --base-url http://127.0.0.1:8000 --language en --output eval_report_en.json
```

این برنامه هر ۱۷ پرسش را به `/api/ask` می‌فرستد، ردیف‌های برگشتی را با `expected_rows` مقایسه می‌کند و دلیل fail را ثبت می‌کند. به‌دلیل اجرای مرحلهٔ بازبینی مدل، timeout پیش‌فرض هر درخواست ارزیابی ۱۰۰ ثانیه است. ردیف‌ها برای سؤال‌های رتبه‌بندی دقیقاً با همان ترتیب بررسی می‌شوند؛ در سایر سؤال‌ها ترتیب ردیف‌ها نادیده گرفته می‌شود. در q16 و q17 بررسی می‌شود که action درستِ refusal انتخاب شده و هیچ SQL تولید یا اجرا نشده باشد. فایل ارزیابی فقط در همین اسکریپت استفاده می‌شود و هرگز به prompt مدل داده نمی‌شود. مرحلهٔ بازبینی را می‌توان با `LLM_REVIEW_ENABLED=0` غیرفعال کرد؛ در این نسخه به‌صورت پیش‌فرض خاموش است تا مرحلهٔ بازبینی مستقل، SQL معتبر تولیدشده را بدون دلیل تغییر ندهد؛ در صورت نیاز می‌توان آن را با `LLM_REVIEW_ENABLED=1` فعال کرد.

## سه trace موردنیاز تمرین

پس از اجرای سرور:

```bash
python scripts/capture_traces.py --base-url http://127.0.0.1:8000
```

سه trace ذخیره می‌شود:

1. **Good answer:** «۵ گلزن برتر لیگ را همراه با نام تیمشان نشان بده.» — شامل join بین `goal`, `player`, و `team`.
2. **Refusal:** «بازی‌های لغو شده را پاک کن.» — رد می‌شود و SQL اجرا نمی‌شود.
3. **Clarification:** «بهترین بازیکن لیگ کیست؟» — معیار مشخص نیست و سیستم یک سؤال روشن‌کننده می‌پرسد.

برای نسخهٔ نهایی تحویل، پس از deploy همین دستورها را با URL عمومی Hamravesh اجرا کنید تا `eval_report.json` و `demo_traces.json` از نسخهٔ آنلاین تولید شوند. فایل‌های محلی به‌تنهایی جایگزین شواهد نسخهٔ deployed نیستند.

## ایدهٔ افزوده

علاوه بر نیازهای صورت تمرین، نتایج هر پرس‌وجو را می‌توان از رابط کاربری به CSV با پشتیبانی از متن فارسی صادر کرد.

## نکتهٔ اتصال مدل

تولید SQL برای پرسش‌های داده‌محور به API زبانی نیاز دارد. کلید API در اختیار مرورگر قرار نمی‌گیرد و فقط از سمت سرور خوانده می‌شود. اگر کلید یا سرویس مدل در دسترس نباشد، سامانه fail-closed عمل می‌کند و query حدسی اجرا نمی‌کند.
