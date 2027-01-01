# النسخ الاحتياطي الكامل المشفّر

## الحالة الحالية

المسار الجديد جاهز للاختبار لكنه **غير مفعّل تلقائياً**. لا ينشئ نسخاً مجدولة ولا يرفع أي ملف إلا بعد تفعيل صريح من المالك. مسار النسخ الكامل القديم غير المشفّر ما زال محجوباً. كذلك تم تعطيل رفع لقطات الذاكرة القديمة غير المشفّرة إلى Google Drive افتراضياً؛ استعادة النسخ القديمة تظل متاحة للمالك.

## التشفير ومفتاح الاستعادة

يتطلب المسار تثبيت أداة `age` و`age-keygen` في Termux والتحقق من وجودهما قبل الاستخدام. اختبارات CI تثبت إنشاء مفتاح مؤقت وتشفير نسخة واختبار فكها واستعادتها في بيئة مؤقتة.

يستخدم المسار الجديد أداة `age` بتشفير موثّق. يتم إنشاء زوج مفاتيح منفصل:

- المفتاح العام `age1...` يستخدم للتشفير، ويمكن وضعه في `DOOZ_BACKUP_RECIPIENT`.
- ملف الهوية الخاص هو مفتاح الاستعادة. يجب حفظه خارج المشروع وعلى وسيط آمن منفصل، وعدم رفعه إلى Drive أو إضافته إلى Git أو إرساله في المحادثات.

إنشاء هوية استعادة محلية:

```bash
dooz backup-encrypted --init-key
```

الأمر يطبع المفتاح العام فقط. لا يطبع المفتاح الخاص.

## ما الذي يدخل في النسخة؟

- ملفات المشروع المتتبعة وغير المتتبعة الموجودة داخل مجلد المشروع، بما فيها الشيفرة والواجهة والوثائق والاختبارات وقوالب Android.
- مجلد البيانات، بما فيه قاعدة SQLite والذاكرة وسجل المحادثات والمرفقات والإعدادات غير السرية.
- قواعد SQLite تُنسخ باستخدام SQLite online backup API إلى الذاكرة، ثم تدخل مباشرة في تدفق التشفير؛ لا يُنشأ ملف ZIP غير مشفّر دائم على القرص.

## ما الذي يُستبعد؟

- `.env` وملفات البيئة السرية، ومخزن `allowed_external`.
- `platform_keys.json` وملفات بيانات الاعتماد ومفاتيح API والشهادات ومفاتيح التوقيع.
- السجلات والملفات المؤقتة والكاش ومخرجات البناء والنسخ السابقة.
- مفاتيح استعادة age نفسها.

## إنشاء نسخة يدوياً بعد موافقة المالك

بعد تثبيت `age` وإضافة المفتاح العام، لا يزال الإنشاء متوقفاً حتى تفعيل المتغير صراحة:

```bash
export DOOZ_ENABLE_ENCRYPTED_PROJECT_BACKUP=1
export DOOZ_BACKUP_RECIPIENT='age1...'
dooz backup-encrypted --create
```

ينشئ الملف المشفّر في `data/backups/encrypted/` بصلاحيات محلية مقيدة. لا يتم رفعه تلقائياً.

للرفع، يجب أن يكون `DOOZ_RCLONE_REMOTE` اسماً لـ rclone remote من النوع `crypt`، ثم يضاف الخيار الصريح `--upload`:

```bash
dooz backup-encrypted --create --upload
```

## اختبار الاستعادة

```bash
export DOOZ_BACKUP_IDENTITY="$HOME/.config/zimil/backup.agekey"
dooz backup-encrypted --restore-test data/backups/encrypted/zimil-project-....zip.age
```

الاختبار يفك التشفير إلى ملف مؤقت، ويتحقق من manifest وSHA-256 لكل ملف، ويستخرج إلى مجلد مؤقت، وينفذ `PRAGMA quick_check` على قواعد SQLite. لا يستبدل بيانات التشغيل الحية.

**مهم:** اختبار الاستعادة لا يعني أن الاستبدال المباشر لبيانات التشغيل تم تفعيله. الاستعادة الحية تحتاج خطوة مستقلة وموافقة صريحة، مع خطة رجوع قبل استبدال أي قاعدة بيانات.

## النسخ القديمة

- `scripts/drive_backup.py`: مسار النسخ الكامل القديم غير المشفّر محجوب.
- `zimil/ops/backup.py`: رفع JSON الذاكرة القديم إلى Drive محجوب افتراضياً.
- `scripts/daily_backup_rclone.sh`: لقطة ذاكرة محلية منفصلة، بصلاحيات 700 للمجلد و600 للملفات؛ لا يرفع إلى rclone إلا إذا كان remote من النوع `crypt`. هذه اللقطة ليست نسخة المشروع الكاملة المشفّرة.

لا يتم تفعيل النسخ المجدول أو الرفع التلقائي قبل موافقة المالك بعد اختبار الاستعادة.


### Restore safety and fidelity

Format version 2 records each file's safe POSIX permission bits in the authenticated manifest. The restore validator applies those modes in its isolated staging directory, so executable Termux scripts do not silently lose their executable bit. It rejects non-canonical paths, case-insensitive secret/credential names, symlink-like path tricks, oversized individual files, and archives whose total uncompressed size or file count exceeds the restore limits. The staging restore test validates hashes, SQLite integrity, and restored modes without touching the live project.

The restore test is intentionally non-destructive: it extracts only into a private temporary staging directory and never overwrites the running project. A live in-place restore command is not enabled or claimed as complete; it requires a separate owner-approved transactional restore workflow and rollback plan.

### Legacy Drive path retirement

The former plaintext full-project command and web endpoint are permanently retired; setting the old `DOOZ_ENABLE_PROJECT_BACKUP` variable cannot re-enable them. Legacy Drive memory upload/restore endpoints, their UI controls, and the recurring watcher are disabled by default. The compatibility escape hatch `DOOZ_ENABLE_LEGACY_PLAINTEXT_DRIVE_BACKUP=1` exists only for explicit legacy recovery and must not be set as part of the encrypted project-backup workflow. The encrypted full-project CLI remains a separate, manually invoked opt-in and is not scheduled or uploaded automatically.
