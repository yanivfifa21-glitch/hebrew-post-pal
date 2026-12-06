# YouTube Studio – שלב 1: העלאה ותזמון

התוכנה מעלה סרטון מוכן ליוטיוב עם כותרת, תיאור, תגיות ותמונה ממוזערת, ומתזמנת אותו למשבצת הפנויה הבאה בלוח השבועי של הערוץ (ברירת מחדל: סרטון ארוך אחד ו-2 שורטים בשבוע).
כל ערוץ מחובר בנפרד, אז אפשר לנהל כמה ערוצים במקביל.

## התקנה חד-פעמית (Windows)

1. מתקינים Python מ-python.org ומסמנים בהתקנה **Add python.exe to PATH**.
2. מעתיקים את התיקייה `youtube-studio` למחשב, למשל ל-`C:\Users\yaniv\Desktop\יוטיוב\youtube-studio`.
3. לוחצים פעמיים על `setup.bat`. הוא מתקין את מה שצריך בתוך התיקייה עצמה.

מכאן כל פקודה רצה דרך `studio.bat`. פותחים את התיקייה, כותבים `cmd` בשורת הכתובת של הסייר ולוחצים Enter. בחלון שנפתח כותבים למשל `studio queue`.

## שלב 1: חיבור ל-Google Cloud (חינם, פעם אחת)

1. נכנסים ל-console.cloud.google.com ויוצרים פרויקט חדש, למשל `youtube-studio`.
2. **APIs & Services → Library**: מחפשים **YouTube Data API v3** ולוחצים Enable.
3. **APIs & Services → OAuth consent screen** (נקרא גם Google Auth Platform):
   - User type: **External**. שם האפליקציה: כל שם. מייל תמיכה: המייל שלך.
   - ב-Audience מוסיפים את המייל שלך כ-Test user.
   - אחרי שהחיבור עובד, לוחצים **Publish app** כדי לעבור ל-**In production**. בלי זה ההתחברות פגה כל 7 ימים. מסך "Google hasn't verified this app" שיופיע בהתחברות תקין לשימוש אישי: Advanced, ואז Go to ...
4. **APIs & Services → Credentials → Create credentials → OAuth client ID**: סוג **Desktop app**. מורידים את קובץ ה-JSON.
5. שומרים אותו בשם `client_secret.json` בתוך תיקייה חדשה בשם `secrets` בתוך `youtube-studio`.

> אל תשלח את `client_secret.json` או את התיקייה `secrets` לאף אחד, גם לא בצ'אט. הם כבר מוחרגים מ-git.

## שלב 2: חיבור ערוץ

```
studio auth SETFREQ
```

נפתח דפדפן. מתחברים ובוחרים את ערוץ היוטיוב הנכון. אם יש כמה ערוצים באותו חשבון, Google שואלת איזה. בסוף התוכנה מדפיסה לאיזה ערוץ התחברה.
ערוץ נוסף: `studio new-channel STORIES`, עורכים את `channels\STORIES\channel.json`, ואז `studio auth STORIES`.

## שלב 3: העלאת סרטון

```
studio new-project SETFREQ "LOCK IN 🔒 1 Hour Gym Workout Mix | Dark Phonk × Industrial Techno | SETFREQ"
```

נוצרת תיקייה `channels\SETFREQ\projects\<תאריך>_lock-in-1-hour-gym-workout-mix`:

| מה | איפה |
| --- | --- |
| הסרטון הסופי | `render\final.mp4` |
| תמונה ממוזערת (JPG/PNG, עד 2MB, 1280x720) | `thumbnail.jpg` |
| תיאור ותגיות | `metadata.json`, בשדות `description` ו-`tags` |

שורט: מוסיפים `--type short` לפקודה. הסרטון אנכי 9:16 ועד 3 דקות.

```
studio check SETFREQ/2026-12-14_lock-in-1-hour-gym-workout-mix     בדיקה מול המגבלות של יוטיוב
studio approve SETFREQ/2026-12-14_lock-in-1-hour-gym-workout-mix   אישור שלך: בלי זה אין העלאה
studio upload SETFREQ/2026-12-14_lock-in-1-hour-gym-workout-mix --dry-run   מראה מה יישלח, בלי להעלות
studio upload SETFREQ/2026-12-14_lock-in-1-hour-gym-workout-mix    העלאה ותזמון למשבצת הפנויה הבאה
```

פקודות נוספות:

| פקודה | מה היא עושה |
| --- | --- |
| `studio plan SETFREQ` | המשבצות הפנויות הבאות, בשעון הערוץ ובשעון ישראל |
| `studio queue` | כל הפרויקטים, הסטטוס שלהם וקישור ליוטיוב |
| `studio upload-ready` | מעלה את כל מה שאושר, לפי הסדר |
| `studio upload ... --at 2026-12-18T22:00:00Z` | תזמון לשעה מסוימת (בזמן UTC) |
| `studio whoami` | לאיזה ערוץ יוטיוב כל ערוץ מחובר |

## הגדרות ערוץ: `channels\<ערוץ>\channel.json`

| שדה | משמעות |
| --- | --- |
| `timezone` | אזור הזמן של לוח הפרסום. ב-SETFREQ זה ניו יורק, כי הקהל דובר אנגלית |
| `schedule` | המשבצות השבועיות. ברירת מחדל: ארוך ביום חמישי 17:00, שורטים בשלישי ובשבת 12:00 |
| `default_tags` | תגיות שמתווספות לכל סרטון |
| `description_footer` | טקסט שמתווסף לסוף כל תיאור |
| `contains_synthetic_media` | סימון תוכן AI ביוטיוב. נשאר `true` |
| `category_id` | 10 = מוזיקה, 24 = בידור, 22 = אנשים ובלוגים |
| `min_lead_hours` | כמה שעות לפחות בין ההעלאה למשבצת |

## חשוב לדעת

- **ביקורת API של Google:** עד שהביקורת מאושרת, סרטונים שעולים דרך ה-API ננעלים כפרטיים, וגם תזמון לא יפרסם אותם. מגישים מיד את הטופס *YouTube API Services – Audit and Quota Extension Form* (support.google.com/youtube/contact/yt_api_form). כותבים שזה כלי פנימי להעלאה לערוצים שלך, עם בדיקה אנושית לפני כל העלאה. עד האישור: התוכנה מעלה הכול, ואת הפרסום משנים ידנית ב-YouTube Studio.
- **מכסה:** כ-6 העלאות ביום לכל הערוצים ביחד. זה מספיק ל-3 סרטונים בשבוע לכל ערוץ.
- **סרטונים מעל 15 דקות ותמונה ממוזערת מותאמת** דורשים ערוץ מאומת בטלפון (youtube.com/verify). אם התמונה נכשלת, הסרטון עדיין עולה ומופיעה אזהרה.
- המערכת לא תעלה פרויקט שלא אישרת, ולא תעלה את אותו פרויקט פעמיים.

## בדיקות (למפתחים)

```
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pytest
```
