# بلاطات خريطة الكاميرات: خدمة Siraj المطلوبة

يفوّض تطبيق Camera Archive Management 3.0 الجغرافيا والبلاطات إلى **Siraj Research `v2.14.0` أو أحدث**. يتحقق Camera من صلاحية قراءة الكاميرات ومن الطبقة والإحداثيات ثم يستدعي Siraj؛ لا يعرّف مزودين ولا يجلب البلاطات مباشرة ولا يقرأ مجلد `private/cam_tiles` القديم ولا يمتلك ذاكرة البلاطات.

## Siraj يملك السياسة والتخزين

- تتحكم **Geo Settings** في Siraj بالطبقات المفعّلة والطبقة الافتراضية والجلب والمفاتيح والذاكرة. إعدادات البلاطات القديمة في Camera للقراءة فقط ولا تؤثر في الجلب.
- يعيد Siraj الطبقات المفعّلة بالترتيب الذي يضع الافتراضية أولاً، ويعرض دائماً الطبقة `local`: خريطة يرسمها الخادم من الحدود المخزنة دون مزود خارجي. تبقى *الشبكة الفارغة* خياراً يرسمه المتصفح عندما لا يراد أي صورة.
- يقدم Siraj حزم الخرائط، ثم البلاطات المخزنة، ثم المزود المسموح به. قد يعيد بلاطة مكبّرة أو خريطة حدود محلية عندما لا تتوفر بلاطة كاملة؛ وقد يعيد صورة شفافة للتراكب غير المتاح. يملك Siraj سياسة الاتصال وإعادة المحاولة.
- يأتي الإسناد من Siraj، ويشمل إسناد حزمة الخرائط عند وجودها. لا يخمن Camera الإسناد ولا يعرض عناوين المزود أو مفاتيحه.
- الذاكرة المشتركة في `sites/<site>/private/siraj_tile_cache` ولا تدخل في `bench backup --with-files`. انسخها منفصلة إذا أردت الاحتفاظ بالبلاطات المخزنة. تدار حزم الخرائط بواسطة Siraj.

## واجهة Camera

| نقطة النهاية | السلوك |
|---|---|
| `camera_archive_management.api.tiles.config` | تعيد طبقات Siraj المفعّلة والافتراضية والإسناد والتكبير و`local`. يمكن تمرير `layer` لقراءة حالة مزود تلك الطبقة دون تغيير الافتراضية. تتطلب قراءة Camera. |
| `camera_archive_management.api.tiles.tile` | تقبل `layer`, `variant=base\|overlay`, `z`, `x`, `y`. الإحداثيات أعداد صحيحة، `0 <= z <= 22`, `0 <= x,y < 2^z`. يحدد Siraj التكبير الأصلي واستجابة الصورة. تتطلب قراءة Camera. |
| `camera_archive_management.api.tiles.provider` | تعيد حالة الطبقة `ready` أو `disabled` أو `paused` أو `trying`، ومعها `text` أو `retry_in` عند توفرها. تتطلب قراءة Camera. |
| `camera_archive_management.api.tiles.companion_status` | تشخيص من الخادم فقط: التثبيت والإصدار والعقد والإعدادات وأسماء الطبقات دون مفاتيح المزود. |

يتصل المتصفح فقط بـ Bench. يعيد Camera طلب بدائل Siraj فقط عندما تسمح حالة المزود بذلك، ولا يتصل بعنوان خارجي ولا يعيد المحاولة بلا نهاية. لا يستعلم عن طبقة `local` كمزود. يحافظ Camera على حالة HTTP وترويسات Siraj ويضبط `Cache-Control: private, max-age=3600`.

## التحقق على الموقع

من جذر Bench:

```bash
bench --site <site> execute camera_archive_management.api.tiles.companion_status
```

يجب أن تكون `installed`, `importable`, `version_ok`, `contract_ok`, `settings_ok` صحيحة، و`minimum_version` بقيمة `2.14.0`، وأن تتضمن `layers` قيمة `local`.

من متصفح Desk بعد تسجيل الدخول:

```js
fetch('/api/method/camera_archive_management.api.tiles.config')
  .then(async response => console.log(response.status, await response.json()));
fetch('/api/method/camera_archive_management.api.tiles.tile?layer=local&variant=base&z=9&x=305&y=208')
  .then(response => console.log(response.status, response.headers.get('content-type')));
```

يحدد Siraj البدائل بعرض `510` للخريطة المحلية، و`508` للبلاطات المكبرة، و`1` للتراكب الشفاف. هذه ليست أخطاء. راجع شروط المزود والإسناد في Siraj قبل تفعيل الجلب. لا تغطي الذاكرة الخادمية انقطاع المتصفح عن Bench؛ ولا يثبت Camera خدمة عامل لتخزين البلاطات في المتصفح.
