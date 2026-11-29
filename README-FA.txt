RyClient — آپلود با یک کلیک و Build روی GitHub

1) این دو فایل را کنار هم قرار بده:
   - START-RYCLIENT-BUILD.bat
   - Invoke-RyClient-GitHubBuild.ps1

2) بهتر است هر دو فایل را داخل پوشهٔ اصلی سورس RyClient کپی کنی؛ همان پوشه‌ای که این موارد را دارد:
   - Cargo.toml
   - packages\oneclient_app\Cargo.toml

3) روی START-RYCLIENT-BUILD.bat دوبار کلیک کن.
   اگر اسکریپت نتوانست پوشهٔ سورس را خودکار تشخیص دهد، مسیر آن را یک بار وارد کن.

4) یک GitHub Personal Access Token وارد کن. توکن باید برای ReutMC/RyClient این دسترسی‌ها را داشته باشد:
   - Contents: Read and write
   - Workflows: Read and write
   - Pull requests: Read and write

   توکن در فایل ذخیره نمی‌شود. آن را برای هیچ‌کس ارسال نکن.

5) اسکریپت یک شاخهٔ موقت با نام ci/ryclient-build-... می‌سازد، سورس را آپلود می‌کند، Workflow را اضافه می‌کند و تلاش می‌کند Pull Request بسازد.

6) صفحهٔ GitHub Actions باز می‌شود. پس از تمام شدن workflow، از بخش Artifacts خروجی RyClient-Windows-x64 را دانلود کن.

نکات:
- هیچ دستور cargo build، rustc یا کامپایل روی کامپیوتر اجرا نمی‌شود.
- برای آپلود فقط Git لازم است؛ اگر نصب نباشد، اسکریپت در صورت وجود winget آن را نصب می‌کند.
- پوشه‌های .git، target، node_modules، build و dist آپلود نمی‌شوند.
- فایل‌های .env، کلیدهای خصوصی و فایل‌های credentials از آپلود حذف می‌شوند.
- این نسخه build ویندوز x64 را در GitHub Actions اجرا می‌کند. ساخت NSIS installer اختیاری است؛ اگر packaging خطا دهد، خود فایل exe همچنان به‌عنوان artifact آپلود می‌شود.
