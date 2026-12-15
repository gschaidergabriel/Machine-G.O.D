(function () {
  'use strict';

  const languages = 'en de fr es it pt nl pl ru uk tr ar he fa hi ja ko zh'.split(' ');
  const dictionaries = Object.fromEntries(languages.map(language => [language, {}]));

  // Each row follows the language order above. Brand names are shared below.
  const rows = {
    'nav.home':
      'Home|Startseite|Accueil|Inicio|Home|Início|Start|Strona główna|Главная|Головна|Ana sayfa|الرئيسية|בית|خانه|होम|ホーム|홈|首页',
    'nav.history':
      'History|Verlauf|Historique|Historial|Cronologia|Histórico|Geschiedenis|Historia|История|Історія|Geçmiş|السجل|היסטוריה|سابقه|इतिहास|履歴|기록|历史记录',
    'nav.playlists':
      'Playlists|Wiedergabelisten|Playlists|Listas de reproducción|Playlist|Listas de reprodução|Afspeellijsten|Playlisty|Плейлисты|Списки відтворення|Oynatma listeleri|قوائم التشغيل|רשימות ניגון|فهرست‌های پخش|प्लेलिस्ट|再生リスト|재생목록|播放列表',
    'nav.subs':
      'Subscriptions|Abos|Abonnements|Suscripciones|Iscrizioni|Inscrições|Abonnementen|Subskrypcje|Подписки|Підписки|Abonelikler|الاشتراكات|מינויים|اشتراک‌ها|सदस्यताएँ|登録チャンネル|구독|订阅',
    'nav.sources':
      'Sources|Quellen|Sources|Fuentes|Fonti|Fontes|Bronnen|Źródła|Источники|Джерела|Kaynaklar|المصادر|מקורות|منابع|स्रोत|ソース|소스|来源',
    'nav.settings':
      'Settings|Einstellungen|Paramètres|Configuración|Impostazioni|Configurações|Instellingen|Ustawienia|Настройки|Налаштування|Ayarlar|الإعدادات|הגדרות|تنظیمات|सेटिंग्स|設定|설정|设置',
    'nav.taste':
      'Taste profile|Interessenprofil|Profil de goûts|Perfil de gustos|Profilo dei gusti|Perfil de preferências|Interesseprofiel|Profil zainteresowań|Профиль интересов|Профіль інтересів|İlgi profili|ملف الاهتمامات|פרופיל תחומי עניין|نمایهٔ علایق|रुचि प्रोफ़ाइल|興味プロファイル|취향 프로필|兴趣档案',
     'nav.toggle':
      'Toggle sidebar|Sidebar umschalten|Basculer le menu|Alternar barra|Alterna sidebar|Alternar barra lateral|Sidebar togglen|Przełącz pasek|Переключить боковую панель|Перемкнути бічну панель|Kenar çubuğunu değiştir|تبديل الشريط الجانبي|החלף התצוגה הצדדית|نوار کناری را تغییر دهد|साइडबार टॉगल करें|サイドバーの切り替え|사이드바 토글|切换侧边栏',
   'common.loading':
      'Loading…|Wird geladen…|Chargement…|Cargando…|Caricamento…|Carregando…|Laden…|Wczytywanie…|Загрузка…|Завантаження…|Yükleniyor…|جارٍ التحميل…|בטעינה…|در حال بارگیری…|लोड हो रहा है…|読み込み中…|불러오는 중…|正在加载…',
    'common.error':
      'Error|Fehler|Erreur|Error|Errore|Erro|Fout|Błąd|Ошибка|Помилка|Hata|خطأ|שגיאה|خطا|त्रुटि|エラー|오류|错误',
    'common.empty':
      'No results|Keine Ergebnisse|Aucun résultat|No hay resultados|Nessun risultato|Nenhum resultado|Geen resultaten|Brak wyników|Нет результатов|Немає результатів|Sonuç yok|لا توجد نتائج|אין תוצאות|نتیجه‌ای یافت نشد|कोई परिणाम नहीं|結果がありません|결과 없음|没有结果',
    'common.search':
      'Search|Suchen|Rechercher|Buscar|Cerca|Pesquisar|Zoeken|Szukaj|Поиск|Пошук|Ara|بحث|חיפוש|جستجو|खोजें|検索|검색|搜索',
    'common.add':
      'Add|Hinzufügen|Ajouter|Añadir|Aggiungi|Adicionar|Toevoegen|Dodaj|Добавить|Додати|Ekle|إضافة|הוספה|افزودن|जोड़ें|追加|추가|添加',
    'common.remove':
      'Remove|Entfernen|Retirer|Quitar|Rimuovi|Remover|Verwijderen|Usuń|Удалить|Вилучити|Kaldır|إزالة|הסרה|برداشتن|हटाएँ|削除|제거|移除',
    'common.dismiss':
      'Dismiss|Ausblenden|Ignorer|Descartar|Ignora|Dispensar|Negeren|Odrzuć|Скрыть|Приховати|Kapat|تجاهل|הסתרה|نادیده گرفتن|खारिज करें|非表示|숨기기|忽略',
    'common.got_it':
      'Got it|Verstanden|Compris|Entendido|Ho capito|Entendi|Begrepen|Rozumiem|Понятно|Зрозуміло|Anladım|فهمت|הבנתי|متوجه شدم|समझ गया|了解|확인|知道了',
    'common.yes':
      'Yes|Ja|Oui|Sí|Sì|Sim|Ja|Tak|Да|Так|Evet|نعم|כן|بله|हाँ|はい|예|是',
    'common.no':
      'No|Nein|Non|No|No|Não|Nee|Nie|Нет|Ні|Hayır|لا|לא|خیر|नहीं|いいえ|아니요|否',
    'lang.label':
      'Languages|Sprachen|Langues|Idiomas|Lingue|Idiomas|Talen|Języki|Языки|Мови|Diller|اللغات|שפות|زبان‌ها|भाषाएँ|言語|언어|语言',
    'lang.filter':
      'Filter languages…|Sprachen filtern…|Filtrer les langues…|Filtrar idiomas…|Filtra lingue…|Filtrar idiomas…|Talen filteren…|Filtruj języki…|Фильтр языков…|Фільтрувати мови…|Dilleri filtrele…|تصفية اللغات…|סינון שפות…|فیلتر زبان‌ها…|भाषाएँ फ़िल्टर करें…|言語を絞り込む…|언어 필터링…|筛选语言…',
    'search.placeholder':
      'Search videos…|Videos suchen…|Rechercher des vidéos…|Buscar videos…|Cerca video…|Pesquisar vídeos…|Zoek video’s…|Szukaj filmów…|Поиск видео…|Пошук відео…|Video ara…|البحث عن فيديوهات…|חיפוש סרטונים…|جستجوی ویدیوها…|वीडियो खोजें…|動画を検索…|동영상 검색…|搜索视频…',
    'search.enter_query':
      'Enter a search term|Suchbegriff eingeben|Saisissez un terme de recherche|Escribe un término de búsqueda|Inserisci un termine di ricerca|Digite um termo de pesquisa|Voer een zoekterm in|Wpisz hasło wyszukiwania|Введите поисковый запрос|Введіть пошуковий запит|Arama terimi girin|أدخل عبارة البحث|יש להזין מילת חיפוש|عبارت جستجو را وارد کنید|खोज शब्द दर्ज करें|検索語を入力してください|검색어를 입력하세요|请输入搜索词',
    'search.source.all':
      'All sources|Alle Quellen|Toutes les sources|Todas las fuentes|Tutte le fonti|Todas as fontes|Alle bronnen|Wszystkie źródła|Все источники|Усі джерела|Tüm kaynaklar|كل المصادر|כל המקורות|همهٔ منابع|सभी स्रोत|すべてのソース|모든 소스|所有来源',
    'home.all':
      'All|Alle|Tout|Todo|Tutti|Tudo|Alles|Wszystko|Всё|Усе|Tümü|الكل|הכול|همه|सभी|すべて|전체|全部',
    'home.music':
      'Music|Musik|Musique|Música|Musica|Música|Muziek|Muzyka|Музыка|Музика|Müzik|الموسيقى|מוזיקה|موسیقی|संगीत|音楽|음악|音乐',
    'home.gaming':
      'Gaming|Gaming|Jeux vidéo|Videojuegos|Videogiochi|Jogos|Games|Gry|Игры|Ігри|Oyun|الألعاب|גיימינג|بازی|गेमिंग|ゲーム|게임|游戏',
    'home.science':
      'Science|Wissenschaft|Sciences|Ciencia|Scienza|Ciência|Wetenschap|Nauka|Наука|Наука|Bilim|العلوم|מדע|علم|विज्ञान|科学|과학|科学',
    'home.news':
      'News|Nachrichten|Actualités|Noticias|Notizie|Notícias|Nieuws|Wiadomości|Новости|Новини|Haberler|الأخبار|חדשות|اخبار|समाचार|ニュース|뉴스|新闻',
    'home.tech':
      'Technology|Technik|Technologie|Tecnología|Tecnologia|Tecnologia|Technologie|Technologia|Технологии|Технології|Teknoloji|التقنية|טכנולוגיה|فناوری|तकनीक|テクノロジー|기술|科技',
    'home.recommended':
      'Recommended|Empfohlen|Recommandations|Recomendados|Consigliati|Recomendados|Aanbevolen|Polecane|Рекомендации|Рекомендації|Önerilenler|المقترحات|מומלצים|پیشنهادها|सुझाए गए|おすすめ|추천|推荐',
    'channel.noid':
      'Channel ID missing|Kanal-ID fehlt|Identifiant de chaîne manquant|Falta el ID del canal|ID del canale mancante|Falta o ID do canal|Kanaal-ID ontbreekt|Brak identyfikatora kanału|Не указан идентификатор канала|Не вказано ідентифікатор каналу|Kanal kimliği eksik|معرّف القناة مفقود|מזהה הערוץ חסר|شناسهٔ کانال وارد نشده|चैनल आईडी नहीं है|チャンネルIDがありません|채널 ID가 없습니다|缺少频道 ID',
    'channel.subscribers':
      'subscribers|Abonnenten|abonnés|suscriptores|iscritti|inscritos|abonnees|subskrybentów|подписчиков|підписників|abone|مشتركين|מינויים|مشترک|सदस्य|人の登録者|명의 구독자|位订阅者',
    'channel.videos':
      'Videos|Videos|Vidéos|Videos|Video|Vídeos|Video’s|Filmy|Видео|Відео|Videolar|الفيديوهات|סרטונים|ویدیوها|वीडियो|動画|동영상|视频',
    'channel.about':
      'About|Über den Kanal|À propos|Acerca del canal|Informazioni|Sobre o canal|Over het kanaal|O kanale|О канале|Про канал|Kanal hakkında|حول القناة|על הערוץ|دربارهٔ کانال|चैनल के बारे में|チャンネル概要|채널 정보|频道简介',
    'watch.noid':
      'Video ID missing|Video-ID fehlt|Identifiant vidéo manquant|Falta el ID del video|ID del video mancante|Falta o ID do vídeo|Video-ID ontbreekt|Brak identyfikatora filmu|Не указан идентификатор видео|Не вказано ідентифікатор відео|Video kimliği eksik|معرّف الفيديو مفقود|מזהה הסרטון חסר|شناسهٔ ویدیو وارد نشده|वीडियो आईडी नहीं है|動画IDがありません|동영상 ID가 없습니다|缺少视频 ID',
    'watch.play_vlc':
      'Play in VLC|In VLC abspielen|Lire dans VLC|Reproducir en VLC|Riproduci in VLC|Reproduzir no VLC|Afspelen in VLC|Odtwórz w VLC|Воспроизвести в VLC|Відтворити у VLC|VLC’de oynat|تشغيل في VLC|ניגון ב־VLC|پخش در VLC|VLC में चलाएँ|VLCで再生|VLC에서 재생|在 VLC 中播放',
    'watch.play_vlc_full':
      'Play fullscreen in VLC|VLC im Vollbild starten|Lire en plein écran dans VLC|Reproducir en VLC a pantalla completa|Riproduci a schermo intero in VLC|Reproduzir em tela cheia no VLC|Op volledig scherm in VLC afspelen|Odtwórz w VLC na pełnym ekranie|Открыть в VLC на весь экран|Відтворити у VLC на весь екран|VLC’de tam ekran oynat|تشغيل في VLC بملء الشاشة|ניגון במסך מלא ב־VLC|پخش تمام‌صفحه در VLC|VLC में पूरी स्क्रीन पर चलाएँ|VLCで全画面再生|VLC에서 전체 화면 재생|在 VLC 中全屏播放',
    'watch.play_here':
      'Play here|Hier abspielen|Lire ici|Reproducir aquí|Riproduci qui|Reproduzir aqui|Hier afspelen|Odtwórz tutaj|Воспроизвести здесь|Відтворити тут|Burada oynat|تشغيل هنا|ניגון כאן|پخش در اینجا|यहाँ चलाएँ|ここで再生|여기서 재생|在此播放',
    'watch.save':
      'Save to playlist|In Wiedergabeliste speichern|Enregistrer dans une playlist|Guardar en una lista|Salva nella playlist|Salvar na lista|Opslaan in afspeellijst|Zapisz na playliście|Сохранить в плейлист|Зберегти до списку відтворення|Oynatma listesine kaydet|حفظ في قائمة تشغيل|שמירה ברשימת ניגון|ذخیره در فهرست پخش|प्लेलिस्ट में सहेजें|再生リストに保存|재생목록에 저장|保存到播放列表',
    'watch.saved':
      'Saved to playlist|In Wiedergabeliste gespeichert|Ajouté à la playlist|Guardado en la lista|Salvato nella playlist|Salvo na lista|Opgeslagen in afspeellijst|Zapisano na playliście|Сохранено в плейлисте|Збережено до списку відтворення|Oynatma listesine kaydedildi|تم الحفظ في قائمة التشغيل|נשמר ברשימת הניגון|در فهرست پخش ذخیره شد|प्लेलिस्ट में सहेजा गया|再生リストに保存しました|재생목록에 저장했습니다|已保存到播放列表',
    'watch.subscribe':
      'Subscribe|Abonnieren|S’abonner|Suscribirse|Iscriviti|Inscrever-se|Abonneren|Subskrybuj|Подписаться|Підписатися|Abone ol|اشتراك|הרשמה לערוץ|اشتراک|सदस्यता लें|チャンネル登録|구독|订阅',
    'watch.related':
      'Related videos|Ähnliche Videos|Vidéos similaires|Videos relacionados|Video correlati|Vídeos relacionados|Gerelateerde video’s|Podobne filmy|Похожие видео|Схожі відео|İlgili videolar|فيديوهات ذات صلة|סרטונים קשורים|ویدیوهای مرتبط|संबंधित वीडियो|関連動画|관련 동영상|相关视频',
    'watch.seek':
      'Jump to time|Zur Position springen|Aller à la position|Ir al momento|Vai al punto|Ir para a posição|Naar tijdstip|Przejdź do momentu|Перейти к отметке|Перейти до позначки|Zamana atla|انتقال إلى الوقت|מעבר לזמן|رفتن به زمان|समय पर जाएँ|指定位置へ移動|지정 위치로 이동|跳转到指定时间',
    'watch.seek_ph':
      'Time in seconds|Zeit in Sekunden|Position en secondes|Tiempo en segundos|Tempo in secondi|Tempo em segundos|Tijd in seconden|Czas w sekundach|Время в секундах|Час у секундах|Saniye cinsinden zaman|الوقت بالثواني|זמן בשניות|زمان به ثانیه|समय सेकंड में|時間（秒）|시간(초)|时间（秒）',
    'watch.volume':
      'Volume|Lautstärke|Volume|Volumen|Volume|Volume|Volume|Głośność|Громкость|Гучність|Ses düzeyi|مستوى الصوت|עוצמת קול|بلندی صدا|आवाज़|音量|음량|音量',
    'watch.show_more':
      'Show more|Mehr anzeigen|Afficher plus|Mostrar más|Mostra altro|Mostrar mais|Meer tonen|Pokaż więcej|Показать больше|Показати більше|Daha fazla göster|عرض المزيد|הצגת עוד|نمایش بیشتر|और दिखाएँ|もっと見る|더 보기|展开',
    'watch.show_less':
      'Show less|Weniger anzeigen|Afficher moins|Mostrar menos|Mostra meno|Mostrar menos|Minder tonen|Pokaż mniej|Свернуть|Згорнути|Daha az göster|عرض أقل|הצגת פחות|نمایش کمتر|कम दिखाएँ|折りたたむ|접기|收起',
    'playlist.create':
      'Create playlist|Wiedergabeliste erstellen|Créer une playlist|Crear lista de reproducción|Crea playlist|Criar lista de reprodução|Afspeellijst maken|Utwórz playlistę|Создать плейлист|Створити список відтворення|Oynatma listesi oluştur|إنشاء قائمة تشغيل|יצירת רשימת ניגון|ایجاد فهرست پخش|प्लेलिस्ट बनाएँ|再生リストを作成|재생목록 만들기|创建播放列表',
    'playlist.create_prompt':
      'Playlist name|Name der Wiedergabeliste|Nom de la playlist|Nombre de la lista|Nome della playlist|Nome da lista|Naam van afspeellijst|Nazwa playlisty|Название плейлиста|Назва списку відтворення|Oynatma listesi adı|اسم قائمة التشغيل|שם רשימת הניגון|نام فهرست پخش|प्लेलिस्ट का नाम|再生リスト名|재생목록 이름|播放列表名称',
    'playlist.created':
      'Playlist created|Wiedergabeliste erstellt|Playlist créée|Lista creada|Playlist creata|Lista criada|Afspeellijst gemaakt|Utworzono playlistę|Плейлист создан|Список відтворення створено|Oynatma listesi oluşturuldu|تم إنشاء قائمة التشغيل|רשימת הניגון נוצרה|فهرست پخش ایجاد شد|प्लेलिस्ट बनाई गई|再生リストを作成しました|재생목록을 만들었습니다|已创建播放列表',
    'playlist.items':
      'videos|Videos|vidéos|videos|video|vídeos|video’s|filmów|видео|відео|video|فيديو|סרטונים|ویدیو|वीडियो|本の動画|개의 동영상|个视频',
    'playlist.open':
      'Open|Öffnen|Ouvrir|Abrir|Apri|Abrir|Openen|Otwórz|Открыть|Відкрити|Aç|فتح|פתיחה|باز کردن|खोलें|開く|열기|打开',
    'playlist.rename':
      'Rename|Umbenennen|Renommer|Cambiar nombre|Rinomina|Renomear|Naam wijzigen|Zmień nazwę|Переименовать|Перейменувати|Yeniden adlandır|إعادة تسمية|שינוי שם|تغییر نام|नाम बदलें|名前を変更|이름 바꾸기|重命名',
    'playlist.rename_prompt':
      'New playlist name|Neuer Name der Wiedergabeliste|Nouveau nom de la playlist|Nuevo nombre de la lista|Nuovo nome della playlist|Novo nome da lista|Nieuwe naam voor de afspeellijst|Nowa nazwa playlisty|Новое название плейлиста|Нова назва списку відтворення|Yeni oynatma listesi adı|الاسم الجديد لقائمة التشغيل|שם חדש לרשימת הניגון|نام جدید فهرست پخش|प्लेलिस्ट का नया नाम|再生リストの新しい名前|새 재생목록 이름|播放列表的新名称',
    'playlist.renamed':
      'Playlist renamed|Wiedergabeliste umbenannt|Playlist renommée|Nombre de la lista cambiado|Playlist rinominata|Lista renomeada|Naam van afspeellijst gewijzigd|Zmieniono nazwę playlisty|Плейлист переименован|Список відтворення перейменовано|Oynatma listesi yeniden adlandırıldı|تم تغيير اسم قائمة التشغيل|שם רשימת הניגון שונה|نام فهرست پخش تغییر کرد|प्लेलिस्ट का नाम बदला गया|再生リスト名を変更しました|재생목록 이름을 바꿨습니다|已重命名播放列表',
    'playlist.delete':
      'Delete|Löschen|Supprimer|Eliminar|Elimina|Excluir|Verwijderen|Usuń|Удалить|Видалити|Sil|حذف|מחיקה|حذف|मिटाएँ|削除|삭제|删除',
    'playlist.delete_confirm':
      'Delete “{name}”?|„{name}“ löschen?|Supprimer « {name} » ?|¿Eliminar «{name}»?|Eliminare «{name}»?|Excluir “{name}”?|‘{name}’ verwijderen?|Usunąć „{name}”?|Удалить «{name}»?|Видалити «{name}»?|“{name}” silinsin mi?|هل تريد حذف «{name}»؟|למחוק את ״{name}״?|«{name}» حذف شود؟|“{name}” मिटाएँ?|「{name}」を削除しますか？|‘{name}’을(를) 삭제할까요?|删除“{name}”？',
    'playlist.deleted':
      'Playlist deleted|Wiedergabeliste gelöscht|Playlist supprimée|Lista eliminada|Playlist eliminata|Lista excluída|Afspeellijst verwijderd|Usunięto playlistę|Плейлист удалён|Список відтворення видалено|Oynatma listesi silindi|تم حذف قائمة التشغيل|רשימת הניגון נמחקה|فهرست پخش حذف شد|प्लेलिस्ट मिटाई गई|再生リストを削除しました|재생목록을 삭제했습니다|已删除播放列表',
    'playlist.empty':
      'No playlists yet|Noch keine Wiedergabelisten|Aucune playlist pour le moment|Aún no hay listas|Non ci sono ancora playlist|Ainda não há listas|Nog geen afspeellijsten|Nie ma jeszcze playlist|Плейлистов пока нет|Списків відтворення ще немає|Henüz oynatma listesi yok|لا توجد قوائم تشغيل بعد|אין עדיין רשימות ניגון|هنوز فهرست پخشی وجود ندارد|अभी कोई प्लेलिस्ट नहीं है|再生リストはまだありません|아직 재생목록이 없습니다|还没有播放列表',
    'playlist.empty_items':
      'This playlist is empty|Diese Wiedergabeliste ist leer|Cette playlist est vide|Esta lista está vacía|Questa playlist è vuota|Esta lista está vazia|Deze afspeellijst is leeg|Ta playlista jest pusta|Этот плейлист пуст|Цей список відтворення порожній|Bu oynatma listesi boş|قائمة التشغيل هذه فارغة|רשימת הניגון הזו ריקה|این فهرست پخش خالی است|यह प्लेलिस्ट खाली है|この再生リストは空です|이 재생목록은 비어 있습니다|此播放列表为空',
    'playlist.not_found':
      'Playlist not found|Wiedergabeliste nicht gefunden|Playlist introuvable|No se encontró la lista|Playlist non trovata|Lista não encontrada|Afspeellijst niet gevonden|Nie znaleziono playlisty|Плейлист не найден|Список відтворення не знайдено|Oynatma listesi bulunamadı|لم يتم العثور على قائمة التشغيل|רשימת הניגון לא נמצאה|فهرست پخش پیدا نشد|प्लेलिस्ट नहीं मिली|再生リストが見つかりません|재생목록을 찾을 수 없습니다|未找到播放列表',
    'playlist.play_all':
      'Play all|Alles abspielen|Tout lire|Reproducir todo|Riproduci tutto|Reproduzir tudo|Alles afspelen|Odtwórz wszystko|Воспроизвести всё|Відтворити все|Tümünü oynat|تشغيل الكل|ניגון הכול|پخش همه|सभी चलाएँ|すべて再生|모두 재생|全部播放',
    'playlist.remove':
      'Remove from playlist|Aus Wiedergabeliste entfernen|Retirer de la playlist|Quitar de la lista|Rimuovi dalla playlist|Remover da lista|Uit afspeellijst verwijderen|Usuń z playlisty|Убрать из плейлиста|Вилучити зі списку відтворення|Listeden kaldır|إزالة من قائمة التشغيل|הסרה מרשימת הניגון|برداشتن از فهرست پخش|प्लेलिस्ट से हटाएँ|再生リストから削除|재생목록에서 제거|从播放列表移除',
    'playlist.removed':
      'Removed from playlist|Aus Wiedergabeliste entfernt|Retiré de la playlist|Quitado de la lista|Rimosso dalla playlist|Removido da lista|Uit afspeellijst verwijderd|Usunięto z playlisty|Убрано из плейлиста|Вилучено зі списку відтворення|Listeden kaldırıldı|تمت الإزالة من قائمة التشغيل|הוסר מרשימת הניגון|از فهرست پخش برداشته شد|प्लेलिस्ट से हटाया गया|再生リストから削除しました|재생목록에서 제거했습니다|已从播放列表移除',
    'history.clear':
      'Clear history|Verlauf löschen|Effacer l’historique|Borrar historial|Cancella cronologia|Limpar histórico|Geschiedenis wissen|Wyczyść historię|Очистить историю|Очистити історію|Geçmişi temizle|مسح السجل|ניקוי היסטוריה|پاک کردن سابقه|इतिहास साफ़ करें|履歴を消去|기록 지우기|清除历史记录',
    'history.clear_confirm':
      'Clear your watch history?|Wiedergabeverlauf löschen?|Effacer votre historique de visionnage ?|¿Borrar tu historial de reproducción?|Cancellare la cronologia di visione?|Limpar seu histórico de exibição?|Je kijkgeschiedenis wissen?|Wyczyścić historię oglądania?|Очистить историю просмотров?|Очистити історію переглядів?|İzleme geçmişiniz temizlensin mi?|هل تريد مسح سجل المشاهدة؟|לנקות את היסטוריית הצפייה?|سابقهٔ تماشا پاک شود؟|देखने का इतिहास साफ़ करें?|視聴履歴を消去しますか？|시청 기록을 지울까요?|清除观看历史记录？',
    'history.cleared':
      'History cleared|Verlauf gelöscht|Historique effacé|Historial borrado|Cronologia cancellata|Histórico limpo|Geschiedenis gewist|Wyczyszczono historię|История очищена|Історію очищено|Geçmiş temizlendi|تم مسح السجل|ההיסטוריה נוקתה|سابقه پاک شد|इतिहास साफ़ किया गया|履歴を消去しました|기록을 지웠습니다|已清除历史记录',
    'history.empty':
      'No watch history yet|Noch kein Wiedergabeverlauf|Aucun historique de visionnage|Aún no hay historial de reproducción|Nessuna cronologia di visione|Ainda não há histórico de exibição|Nog geen kijkgeschiedenis|Brak historii oglądania|История просмотров пуста|Історія переглядів порожня|Henüz izleme geçmişi yok|لا يوجد سجل مشاهدة بعد|אין עדיין היסטוריית צפייה|هنوز سابقهٔ تماشایی وجود ندارد|अभी देखने का कोई इतिहास नहीं है|視聴履歴はまだありません|아직 시청 기록이 없습니다|还没有观看记录',
    'subs.empty':
      'No subscriptions yet|Noch keine Abos|Aucun abonnement pour le moment|Aún no hay suscripciones|Non ci sono ancora iscrizioni|Ainda não há inscrições|Nog geen abonnementen|Nie ma jeszcze subskrypcji|Подписок пока нет|Підписок ще немає|Henüz abonelik yok|لا توجد اشتراكات بعد|אין עדיין מינויים|هنوز اشتراکی وجود ندارد|अभी कोई सदस्यता नहीं है|登録チャンネルはまだありません|아직 구독한 채널이 없습니다|还没有订阅',
    'subs.unsubscribe':
      'Unsubscribe|Abo beenden|Se désabonner|Cancelar suscripción|Annulla iscrizione|Cancelar inscrição|Abonnement opzeggen|Anuluj subskrypcję|Отписаться|Відписатися|Abonelikten çık|إلغاء الاشتراك|ביטול מינוי|لغو اشتراک|सदस्यता रद्द करें|登録解除|구독 취소|取消订阅',
    'subs.unsubscribe_confirm':
      'Unsubscribe from “{name}”?|Abo für „{name}“ beenden?|Se désabonner de « {name} » ?|¿Cancelar la suscripción a «{name}»?|Annullare l’iscrizione a «{name}»?|Cancelar a inscrição em “{name}”?|Abonnement op ‘{name}’ opzeggen?|Anulować subskrypcję „{name}”?|Отписаться от «{name}»?|Відписатися від «{name}»?|“{name}” aboneliği iptal edilsin mi?|هل تريد إلغاء الاشتراك في «{name}»؟|לבטל את המינוי ל־״{name}״?|اشتراک «{name}» لغو شود؟|“{name}” की सदस्यता रद्द करें?|「{name}」の登録を解除しますか？|‘{name}’ 구독을 취소할까요?|取消订阅“{name}”？',
    'subs.unsubscribed':
      'Unsubscribed|Abo beendet|Abonnement annulé|Suscripción cancelada|Iscrizione annullata|Inscrição cancelada|Abonnement opgezegd|Anulowano subskrypcję|Подписка отменена|Підписку скасовано|Abonelik iptal edildi|تم إلغاء الاشتراك|המינוי בוטל|اشتراک لغو شد|सदस्यता रद्द की गई|登録を解除しました|구독을 취소했습니다|已取消订阅',
    'sources.checking':
      'Checking…|Wird geprüft…|Vérification…|Comprobando…|Verifica…|Verificando…|Controleren…|Sprawdzanie…|Проверка…|Перевірка…|Kontrol ediliyor…|جارٍ الفحص…|בבדיקה…|در حال بررسی…|जाँच हो रही है…|確認中…|확인 중…|正在检查…',
    'sources.healthy':
      'Available|Verfügbar|Disponible|Disponible|Disponibile|Disponível|Beschikbaar|Dostępne|Доступен|Доступне|Erişilebilir|متاح|זמין|در دسترس|उपलब्ध|利用可能|사용 가능|可用',
    'sources.unhealthy':
      'Unavailable|Nicht verfügbar|Indisponible|No disponible|Non disponibile|Indisponível|Niet beschikbaar|Niedostępne|Недоступен|Недоступне|Erişilemiyor|غير متاح|לא זמין|در دسترس نیست|अनुपलब्ध|利用不可|사용 불가|不可用',
    'sources.toggled':
      'Source updated|Quelle aktualisiert|Source mise à jour|Fuente actualizada|Fonte aggiornata|Fonte atualizada|Bron bijgewerkt|Zaktualizowano źródło|Источник обновлён|Джерело оновлено|Kaynak güncellendi|تم تحديث المصدر|המקור עודכן|منبع به‌روز شد|स्रोत अपडेट हुआ|ソースを更新しました|소스를 업데이트했습니다|已更新来源',
    'sources.confirm_remove':
      'Remove this source?|Diese Quelle entfernen?|Retirer cette source ?|¿Quitar esta fuente?|Rimuovere questa fonte?|Remover esta fonte?|Deze bron verwijderen?|Usunąć to źródło?|Удалить этот источник?|Вилучити це джерело?|Bu kaynak kaldırılsın mı?|هل تريد إزالة هذا المصدر؟|להסיר את המקור הזה?|این منبع برداشته شود؟|इस स्रोत को हटाएँ?|このソースを削除しますか？|이 소스를 제거할까요?|移除此来源？',
    'sources.removed':
      'Source removed|Quelle entfernt|Source retirée|Fuente quitada|Fonte rimossa|Fonte removida|Bron verwijderd|Usunięto źródło|Источник удалён|Джерело вилучено|Kaynak kaldırıldı|تمت إزالة المصدر|המקור הוסר|منبع برداشته شد|स्रोत हटाया गया|ソースを削除しました|소스를 제거했습니다|已移除来源',
    'sources.add_title':
      'Add a source|Quelle hinzufügen|Ajouter une source|Añadir una fuente|Aggiungi una fonte|Adicionar uma fonte|Bron toevoegen|Dodaj źródło|Добавить источник|Додати джерело|Kaynak ekle|إضافة مصدر|הוספת מקור|افزودن منبع|स्रोत जोड़ें|ソースを追加|소스 추가|添加来源',
    'sources.type':
      'Source type|Quellentyp|Type de source|Tipo de fuente|Tipo di fonte|Tipo de fonte|Brontype|Typ źródła|Тип источника|Тип джерела|Kaynak türü|نوع المصدر|סוג מקור|نوع منبع|स्रोत का प्रकार|ソースの種類|소스 유형|来源类型',
    'sources.name':
      'Source name|Quellenname|Nom de la source|Nombre de la fuente|Nome della fonte|Nome da fonte|Naam van bron|Nazwa źródła|Название источника|Назва джерела|Kaynak adı|اسم المصدر|שם המקור|نام منبع|स्रोत का नाम|ソース名|소스 이름|来源名称',
    'sources.url':
      'Source URL|Quell-URL|URL de la source|URL de la fuente|URL della fonte|URL da fonte|Bron-URL|Adres URL źródła|URL источника|URL джерела|Kaynak URL’si|عنوان URL للمصدر|כתובת המקור|نشانی منبع|स्रोत का URL|ソースURL|소스 URL|来源网址',
    'sources.fill_all':
      'Enter a name and URL|Name und URL eingeben|Saisissez un nom et une URL|Ingresa un nombre y una URL|Inserisci un nome e un URL|Digite um nome e uma URL|Voer een naam en URL in|Wpisz nazwę i adres URL|Введите название и URL|Введіть назву й URL|Bir ad ve URL girin|أدخل اسمًا وعنوان URL|יש להזין שם וכתובת|نام و نشانی را وارد کنید|नाम और URL दर्ज करें|名前とURLを入力してください|이름과 URL을 입력하세요|请输入名称和网址',
    'sources.added':
      'Source added|Quelle hinzugefügt|Source ajoutée|Fuente añadida|Fonte aggiunta|Fonte adicionada|Bron toegevoegd|Dodano źródło|Источник добавлен|Джерело додано|Kaynak eklendi|تمت إضافة المصدر|המקור נוסף|منبع افزوده شد|स्रोत जोड़ा गया|ソースを追加しました|소스를 추가했습니다|已添加来源',
    'settings.content_langs':
      'Content languages|Inhaltssprachen|Langues du contenu|Idiomas del contenido|Lingue dei contenuti|Idiomas do conteúdo|Contenttalen|Języki treści|Языки контента|Мови контенту|İçerik dilleri|لغات المحتوى|שפות תוכן|زبان‌های محتوا|सामग्री की भाषाएँ|コンテンツの言語|콘텐츠 언어|内容语言',
    'settings.content_langs_hint':
      'Select up to {max} languages|Wähle bis zu {max} Sprachen aus|Sélectionnez jusqu’à {max} langues|Selecciona hasta {max} idiomas|Seleziona fino a {max} lingue|Selecione até {max} idiomas|Kies maximaal {max} talen|Wybierz maksymalnie {max} języków|Выберите до {max} языков|Виберіть до {max} мов|En fazla {max} dil seçin|اختر ما يصل إلى {max} لغات|אפשר לבחור עד {max} שפות|تا {max} زبان انتخاب کنید|अधिकतम {max} भाषाएँ चुनें|最大{max}言語を選択できます|최대 {max}개 언어를 선택하세요|最多选择 {max} 种语言',
    'settings.ui_lang':
      'Interface language|Sprache der Oberfläche|Langue de l’interface|Idioma de la interfaz|Lingua dell’interfaccia|Idioma da interface|Interfacetaal|Język interfejsu|Язык интерфейса|Мова інтерфейсу|Arayüz dili|لغة الواجهة|שפת הממשק|زبان رابط کاربری|इंटरफ़ेस की भाषा|表示言語|인터페이스 언어|界面语言',
    'settings.learning':
      'Learning|Lernen|Apprentissage|Aprendizaje|Apprendimento|Aprendizado|Leren|Uczenie|Обучение|Навчання|Öğrenme|التعلّم|למידה|یادگیری|सीखना|学習|학습|学习',
        'settings.appearance':
      'Appearance|Aussehen|Apparence|Apariencia|Aspetto|Aparência|Uiterlijk|Wygląd|Внешний вид|Зовнішній вигляд|Görünüm|المظهر|מראה|ظاهره|स्वरूप|外観|외관|外观',
    'settings.preview':
      'Play a muted preview when hovering a video|Vorschau beim Überfahren mit der Maus anzeigen|Afficher une aperçu muet au survol dune vidéo|Reproducir una vista previa silenciosa al pasar el cursor sobre un video|Riproduci un riepilogo muto al passaggio del mouse su un video|Reproduzir uma visualização mudo ao passar o cursor sobre um vídeo|Ongang Preview bij hoveren|Odtwórz cichy podgląd przy najechaniu na wideo|Воспроизвести тихий превью при наведении на видео|Відтворити тихий перегляд під наведенням на відео|Video üzerine fareyle gelince sessiz ön izleme oynat|تشغيل معاينة مهملة عند تحريك الفأرة فوق الفيديو|הצג תצוגה מרוסקת כאשר מעבירים את העכבר על וידאו|پخش پیش‌نمایش ساکت هنگام رفع نشانگر روی ویدیو|ミュートプレビューを再生|클릭 시 무음 미리보기 재생|在�-hover时播放静音预览',
    'settings.glow':
      'Glow effect on hover|Glow-Effekt beim Überfahren|Effet d'aura au survol|Efecto de brillo al pasar el cursor|Effetto glow al passaggio del mouse|Efeito brilho ao passar o cursor|Glow-effect bij hoveren|Efekt podświetlenia przy najechaniu|Эффект подсвечивания при наведении|Ефект підсвічування при наведенні|Hover'da yayılan ışık efekti|تأثير التوهج عند تحريك الفأرة|היקף הדופק כאשר מעבירים את העכבר|در حالت hover، مؤثر روشنایی|पर बिंदु पर चमक प्रभाव|ホバー時のグロー効果|호버 시 글로우 효과|悬停时光晕效果',
    'settings.density':
      'Density|Dichte|Densité|Densidad|Densità|Densidade|Dichtheid|Gęstość|Плотность|Густота|Yoğunluk|الكثافة|גבה|چگالی|संधी|密度|밀도|密度',
    'settings.density.compact':
      'Compact|Kompakt|Compacte|Compacto|Compatto|Compacto| Compact |Kompakt|Compact|Compact|Yoğun|紧凑|יציב|فشرده|संकुचित|コンパクト|컴팩트|紧凑',
    'settings.density.comfortable':
      'Comfortable|Bequemlich|Confortable|Confortable|Comfortable|Confortável|Comfortabel|Wygodne|Удобный|Зручний|Rahat|مريح|נוח|راحت|सुविज़्ञतापूर्ण|快適|편안|舒适',
    'settings.density.large':
      'Large|Groß|Grand|Grande|Grande|Grande|Groot|Duży|Большой|Великий|Geniş|Bigger|גדול|بزرگ|महंगा|Groß|큰|大',
    'settings.learning_label':

      'Learn from my activity|Aus meiner Aktivität lernen|Apprendre de mon activité|Aprender de mi actividad|Impara dalla mia attività|Aprender com minha atividade|Leren van mijn activiteit|Ucz się na podstawie mojej aktywności|Учиться на моих действиях|Навчатися на моїх діях|Etkinliğimden öğren|التعلّم من نشاطي|למידה מהפעילות שלי|از فعالیت من یاد بگیر|मेरी गतिविधि से सीखें|自分の利用状況から学習する|내 활동에서 학습|根据我的活动学习',
    'settings.learning_hint':
      'Use your activity to personalize recommendations.|Deine Aktivität wird für persönliche Empfehlungen genutzt.|Utilisez votre activité pour personnaliser les recommandations.|Usa tu actividad para personalizar las recomendaciones.|Usa la tua attività per personalizzare i suggerimenti.|Use sua atividade para personalizar as recomendações.|Gebruik je activiteit om aanbevelingen te personaliseren.|Używaj swojej aktywności do personalizacji poleceń.|Использовать ваши действия для подбора рекомендаций.|Використовуйте свої дії для добору рекомендацій.|Önerileri kişiselleştirmek için etkinliğinizi kullanın.|استخدم نشاطك لتخصيص التوصيات.|שימוש בפעילות שלך להתאמה אישית של ההמלצות.|از فعالیت خود برای شخصی‌سازی پیشنهادها استفاده کنید.|सुझावों को वैयक्तिक बनाने के लिए अपनी गतिविधि का इस्तेमाल करें।|利用状況に基づいておすすめを調整します。|활동을 바탕으로 추천을 맞춤 설정합니다.|使用你的活动记录来个性化推荐。',
    'settings.learning_saved':
      'Learning preference saved|Lerneinstellung gespeichert|Préférence d’apprentissage enregistrée|Preferencia de aprendizaje guardada|Preferenza di apprendimento salvata|Preferência de aprendizado salva|Leervoorkeur opgeslagen|Zapisano ustawienie uczenia|Настройка обучения сохранена|Налаштування навчання збережено|Öğrenme tercihi kaydedildi|تم حفظ تفضيل التعلّم|העדפת הלמידה נשמרה|تنظیم یادگیری ذخیره شد|सीखने की सेटिंग सहेजी गई|学習設定を保存しました|학습 설정을 저장했습니다|已保存学习偏好',
    'settings.pause_profile':
      'Pause learning|Lernen pausieren|Suspendre l’apprentissage|Pausar aprendizaje|Sospendi l’apprendimento|Pausar aprendizado|Leren pauzeren|Wstrzymaj uczenie|Приостановить обучение|Призупинити навчання|Öğrenmeyi duraklat|إيقاف التعلّم مؤقتًا|השהיית למידה|توقف موقت یادگیری|सीखना रोकें|学習を一時停止|학습 일시 중지|暂停学习',
    'settings.reset_profile':
      'Reset taste profile|Interessenprofil zurücksetzen|Réinitialiser le profil de goûts|Restablecer el perfil de gustos|Reimposta il profilo dei gusti|Redefinir o perfil de preferências|Interesseprofiel resetten|Zresetuj profil zainteresowań|Сбросить профиль интересов|Скинути профіль інтересів|İlgi profilini sıfırla|إعادة ضبط ملف الاهتمامات|איפוס פרופיל תחומי העניין|بازنشانی نمایهٔ علایق|रुचि प्रोफ़ाइल रीसेट करें|興味プロファイルをリセット|취향 프로필 초기화|重置兴趣档案',
    'settings.confirm_reset_profile':
      'Reset your taste profile?|Dein Interessenprofil zurücksetzen?|Réinitialiser votre profil de goûts ?|¿Restablecer tu perfil de gustos?|Reimpostare il tuo profilo dei gusti?|Redefinir seu perfil de preferências?|Je interesseprofiel resetten?|Zresetować profil zainteresowań?|Сбросить ваш профиль интересов?|Скинути ваш профіль інтересів?|İlgi profiliniz sıfırlansın mı?|هل تريد إعادة ضبط ملف اهتماماتك؟|לאפס את פרופיל תחומי העניין שלך?|نمایهٔ علایق شما بازنشانی شود؟|अपनी रुचि प्रोफ़ाइल रीसेट करें?|興味プロファイルをリセットしますか？|취향 프로필을 초기화할까요?|重置你的兴趣档案？',
    'settings.profile_paused':
      'Learning paused|Lernen pausiert|Apprentissage suspendu|Aprendizaje en pausa|Apprendimento sospeso|Aprendizado pausado|Leren gepauzeerd|Wstrzymano uczenie|Обучение приостановлено|Навчання призупинено|Öğrenme duraklatıldı|تم إيقاف التعلّم مؤقتًا|הלמידה הושהתה|یادگیری موقتاً متوقف شد|सीखना रोक दिया गया|学習を一時停止しました|학습을 일시 중지했습니다|已暂停学习',
    'settings.profile_reset':
      'Taste profile reset|Interessenprofil zurückgesetzt|Profil de goûts réinitialisé|Perfil de gustos restablecido|Profilo dei gusti reimpostato|Perfil de preferências redefinido|Interesseprofiel gereset|Zresetowano profil zainteresowań|Профиль интересов сброшен|Профіль інтересів скинуто|İlgi profili sıfırlandı|تمت إعادة ضبط ملف الاهتمامات|פרופיל תחומי העניין אופס|نمایهٔ علایق بازنشانی شد|रुचि प्रोफ़ाइल रीसेट हुई|興味プロファイルをリセットしました|취향 프로필을 초기화했습니다|已重置兴趣档案',
    'settings.onion_label':
      'Enable onion sources|Onion-Quellen aktivieren|Activer les sources onion|Activar fuentes onion|Abilita le fonti onion|Ativar fontes onion|Onion-bronnen inschakelen|Włącz źródła onion|Включить onion-источники|Увімкнути джерела onion|Onion kaynaklarını etkinleştir|تفعيل مصادر onion|הפעלת מקורות onion|فعال کردن منابع onion|onion स्रोत चालू करें|onionソースを有効にする|onion 소스 활성화|启用 onion 来源',
    'settings.onion_hint':
      'Onion sources require Tor.|Onion-Quellen erfordern Tor.|Les sources onion nécessitent Tor.|Las fuentes onion requieren Tor.|Le fonti onion richiedono Tor.|As fontes onion exigem Tor.|Onion-bronnen vereisen Tor.|Źródła onion wymagają Tor.|Для onion-источников нужен Tor.|Для джерел onion потрібен Tor.|Onion kaynakları Tor gerektirir.|تتطلب مصادر onion استخدام Tor.|מקורות onion דורשים את Tor.|منابع onion به Tor نیاز دارند.|onion स्रोतों के लिए Tor ज़रूरी है।|onionソースにはTorが必要です。|onion 소스에는 Tor가 필요합니다.|onion 来源需要 Tor。',
    'settings.onion_notice':
      'Onion sources are off by default.|Onion-Quellen sind standardmäßig deaktiviert.|Les sources onion sont désactivées par défaut.|Las fuentes onion están desactivadas de forma predeterminada.|Le fonti onion sono disattivate per impostazione predefinita.|As fontes onion ficam desativadas por padrão.|Onion-bronnen staan standaard uit.|Źródła onion są domyślnie wyłączone.|Onion-источники отключены по умолчанию.|Джерела onion вимкнено за замовчуванням.|Onion kaynakları varsayılan olarak kapalıdır.|مصادر onion معطّلة افتراضيًا.|מקורות onion כבויים כברירת מחדל.|منابع onion به‌طور پیش‌فرض غیرفعال‌اند.|onion स्रोत डिफ़ॉल्ट रूप से बंद हैं।|onionソースは初期設定で無効です。|onion 소스는 기본적으로 꺼져 있습니다.|onion 来源默认关闭。',
    'settings.onion_saved':
      'Onion preference saved|Onion-Einstellung gespeichert|Préférence onion enregistrée|Preferencia de onion guardada|Preferenza onion salvata|Preferência de onion salva|Onion-voorkeur opgeslagen|Zapisano ustawienie onion|Настройка onion сохранена|Налаштування onion збережено|Onion tercihi kaydedildi|تم حفظ تفضيل onion|העדפת onion נשמרה|تنظیم onion ذخیره شد|onion सेटिंग सहेजी गई|onion設定を保存しました|onion 설정을 저장했습니다|已保存 onion 偏好',
    'settings.tor_missing':
      'Tor is unavailable|Tor ist nicht verfügbar|Tor est indisponible|Tor no está disponible|Tor non è disponibile|O Tor está indisponível|Tor is niet beschikbaar|Tor jest niedostępny|Tor недоступен|Tor недоступний|Tor kullanılamıyor|Tor غير متاح|Tor אינו זמין|Tor در دسترس نیست|Tor उपलब्ध नहीं है|Torを利用できません|Tor를 사용할 수 없습니다|Tor 不可用',
    'settings.tor_check_failed':
      'Could not check Tor|Tor konnte nicht geprüft werden|Impossible de vérifier Tor|No se pudo comprobar Tor|Impossibile verificare Tor|Não foi possível verificar o Tor|Tor kon niet worden gecontroleerd|Nie udało się sprawdzić Tor|Не удалось проверить Tor|Не вдалося перевірити Tor|Tor denetlenemedi|تعذّر فحص Tor|לא ניתן לבדוק את Tor|بررسی Tor ممکن نبود|Tor की जाँच नहीं हो सकी|Torを確認できませんでした|Tor를 확인할 수 없습니다|无法检查 Tor',
    'settings.onion':
      'Onion sources|Onion-Quellen|Sources onion|Fuentes onion|Fonti onion|Fontes onion|Onion-bronnen|Źródła onion|Onion-источники|Джерела onion|Onion kaynakları|مصادر onion|מקורות onion|منابع onion|onion स्रोत|onionソース|onion 소스|onion 来源',
    'taste.explainable':
      'Recommendation factors|Faktoren für Empfehlungen|Facteurs de recommandation|Factores de recomendación|Fattori di raccomandazione|Fatores de recomendação|Aanbevelingsfactoren|Czynniki rekomendacji|Факторы рекомендаций|Чинники рекомендацій|Öneri etkenleri|عوامل التوصية|גורמי המלצה|عوامل پیشنهاد|सुझाव के आधार|おすすめの判断材料|추천 기준|推荐依据',
    'taste.none':
      'None|Keine|Aucun|Ninguno|Nessuno|Nenhum|Geen|Brak|Нет|Немає|Yok|لا يوجد|אין|هیچ‌کدام|कोई नहीं|なし|없음|无',
    'taste.top_interests':
      'Top interests|Wichtigste Interessen|Principaux centres d’intérêt|Intereses principales|Interessi principali|Principais interesses|Belangrijkste interesses|Główne zainteresowania|Основные интересы|Основні інтереси|Başlıca ilgi alanları|أبرز الاهتمامات|תחומי עניין מובילים|علایق اصلی|मुख्य रुचियाँ|主な興味|주요 관심사|主要兴趣',
    'taste.preferred_langs':
      'Preferred languages|Bevorzugte Sprachen|Langues préférées|Idiomas preferidos|Lingue preferite|Idiomas preferidos|Voorkeurstalen|Preferowane języki|Предпочитаемые языки|Бажані мови|Tercih edilen diller|اللغات المفضّلة|שפות מועדפות|زبان‌های ترجیحی|पसंदीदा भाषाएँ|優先する言語|선호 언어|偏好语言',
    'taste.duration_band':
      'Preferred video length|Bevorzugte Videolänge|Durée de vidéo préférée|Duración de video preferida|Durata video preferita|Duração de vídeo preferida|Gewenste videolengte|Preferowana długość filmów|Предпочитаемая длительность видео|Бажана тривалість відео|Tercih edilen video süresi|مدة الفيديو المفضّلة|משך סרטון מועדף|مدت ترجیحی ویدیو|पसंदीदा वीडियो अवधि|好みの動画の長さ|선호 동영상 길이|偏好视频时长',
    'taste.excluded_channels':
      'Excluded channels|Ausgeschlossene Kanäle|Chaînes exclues|Canales excluidos|Canali esclusi|Canais excluídos|Uitgesloten kanalen|Wykluczone kanały|Исключённые каналы|Виключені канали|Hariç tutulan kanallar|القنوات المستبعدة|ערוצים שהוחרגו|کانال‌های کنارگذاشته‌شده|शामिल न किए गए चैनल|除外したチャンネル|제외된 채널|已排除的频道',
    'taste.excluded_sources':
      'Excluded sources|Ausgeschlossene Quellen|Sources exclues|Fuentes excluidas|Fonti escluse|Fontes excluídas|Uitgesloten bronnen|Wykluczone źródła|Исключённые источники|Виключені джерела|Hariç tutulan kaynaklar|المصادر المستبعدة|מקורות שהוחרגו|منابع کنارگذاشته‌شده|शामिल न किए गए स्रोत|除外したソース|제외된 소스|已排除的来源',
    'taste.learning_status':
      'Learning status|Lernstatus|État de l’apprentissage|Estado del aprendizaje|Stato dell’apprendimento|Status do aprendizado|Leerstatus|Stan uczenia|Статус обучения|Стан навчання|Öğrenme durumu|حالة التعلّم|מצב למידה|وضعیت یادگیری|सीखने की स्थिति|学習状態|학습 상태|学习状态',
    'taste.learning_on':
      'Learning on|Lernen aktiv|Apprentissage activé|Aprendizaje activado|Apprendimento attivo|Aprendizado ativado|Leren aan|Uczenie włączone|Обучение включено|Навчання ввімкнено|Öğrenme açık|التعلّم مفعّل|הלמידה מופעלת|یادگیری فعال است|सीखना चालू है|学習オン|학습 켜짐|学习已开启',
    'taste.learning_off':
      'Learning off|Lernen inaktiv|Apprentissage désactivé|Aprendizaje desactivado|Apprendimento disattivato|Aprendizado desativado|Leren uit|Uczenie wyłączone|Обучение выключено|Навчання вимкнено|Öğrenme kapalı|التعلّم معطّل|הלמידה כבויה|یادگیری غیرفعال است|सीखना बंद है|学習オフ|학습 꺼짐|学习已关闭',
    'taste.events_count':
      'Recorded events: {n}|Erfasste Ereignisse: {n}|Événements enregistrés : {n}|Eventos registrados: {n}|Eventi registrati: {n}|Eventos registrados: {n}|Vastgelegde gebeurtenissen: {n}|Zarejestrowane zdarzenia: {n}|Записано событий: {n}|Записано подій: {n}|Kaydedilen olay: {n}|الأحداث المسجّلة: {n}|אירועים שנרשמו: {n}|رویدادهای ثبت‌شده: {n}|दर्ज की गई घटनाएँ: {n}|記録したイベント数：{n}|기록된 이벤트: {n}|已记录事件：{n}',
    'taste.nn_status':
      'Neural ranker|Neuronales Rankingmodell|Modèle neuronal de classement|Modelo neuronal de clasificación|Modello neurale di ordinamento|Modelo neural de classificação|Neuraal rangschikkingsmodel|Neuronowy model rankingowy|Нейросетевое ранжирование|Нейромережеве ранжування|Sinir ağı sıralama modeli|نموذج الترتيب العصبي|מודל דירוג עצבי|مدل رتبه‌بندی عصبی|न्यूरल रैंकिंग मॉडल|ニューラルランキングモデル|신경망 순위 모델|神经网络排序模型',
    'taste.samples':
      'Samples|Stichproben|Échantillons|Muestras|Campioni|Amostras|Voorbeelden|Próbki|Примеры|Зразки|Örnekler|العينات|דגימות|نمونه‌ها|नमूने|サンプル|샘플|样本',
    'taste.blend':
      'Model weight|Modellgewicht|Poids du modèle|Peso del modelo|Peso del modello|Peso do modelo|Modelgewicht|Waga modelu|Вес модели|Вага моделі|Model ağırlığı|وزن النموذج|משקל המודל|وزن مدل|मॉडल का भार|モデルの重み|모델 가중치|模型权重',
    'taste.version':
      'Version|Version|Version|Versión|Versione|Versão|Versie|Wersja|Версия|Версія|Sürüm|الإصدار|גרסה|نسخه|संस्करण|バージョン|버전|版本',
    'taste.trained':
      'Trained|Trainiert|Entraîné|Entrenado|Addestrato|Treinado|Getraind|Wytrenowany|Обучена|Навчена|Eğitildi|مدرَّب|אומן|آموزش‌دیده|प्रशिक्षित|学習済み|학습 완료|已训练',
    'taste.nn_reset':
      'Reset model|Modell zurücksetzen|Réinitialiser le modèle|Restablecer modelo|Reimposta modello|Redefinir modelo|Model resetten|Zresetuj model|Сбросить модель|Скинути модель|Modeli sıfırla|إعادة ضبط النموذج|איפוס המודל|بازنشانی مدل|मॉडल रीसेट करें|モデルをリセット|모델 초기화|重置模型',
    'taste.confirm_nn_reset':
      'Reset the neural ranking model?|Neuronales Rankingmodell zurücksetzen?|Réinitialiser le modèle neuronal de classement ?|¿Restablecer el modelo neuronal de clasificación?|Reimpostare il modello neurale di ordinamento?|Redefinir o modelo neural de classificação?|Het neurale rangschikkingsmodel resetten?|Zresetować neuronowy model rankingowy?|Сбросить нейросетевую модель ранжирования?|Скинути нейромережеву модель ранжування?|Sinir ağı sıralama modeli sıfırlansın mı?|هل تريد إعادة ضبط نموذج الترتيب العصبي؟|לאפס את מודל הדירוג העצבי?|مدل رتبه‌بندی عصبی بازنشانی شود؟|न्यूरल रैंकिंग मॉडल रीसेट करें?|ニューラルランキングモデルをリセットしますか？|신경망 순위 모델을 초기화할까요?|重置神经网络排序模型？',
    'taste.nn_reset_done':
      'Model reset|Modell zurückgesetzt|Modèle réinitialisé|Modelo restablecido|Modello reimpostato|Modelo redefinido|Model gereset|Zresetowano model|Модель сброшена|Модель скинуто|Model sıfırlandı|تمت إعادة ضبط النموذج|המודל אופס|مدل بازنشانی شد|मॉडल रीसेट हुआ|モデルをリセットしました|모델을 초기화했습니다|已重置模型',
    'taste.nn_train':
      'Train ({n} epochs)|Trainieren ({n} Epochen)|Entraîner ({n} passages)|Entrenar ({n} épocas)|Addestra ({n} epoche)|Treinar ({n} épocas)|Trainen ({n} rondes)|Trenuj ({n} epok)|Обучить (эпох: {n})|Навчити (епох: {n})|Eğit ({n} dönem)|تدريب ({n} دورات)|אימון ({n} סבבים)|آموزش ({n} دوره)|प्रशिक्षित करें ({n} चक्र)|学習する（{n}エポック）|학습 시작({n} 에포크)|训练（{n} 轮）',
    'taste.nn_training':
      'Training ({n} epochs)…|Training läuft ({n} Epochen)…|Entraînement en cours ({n} passages)…|Entrenando ({n} épocas)…|Addestramento in corso ({n} epoche)…|Treinando ({n} épocas)…|Bezig met trainen ({n} rondes)…|Trenowanie ({n} epok)…|Идёт обучение (эпох: {n})…|Триває навчання (епох: {n})…|Eğitiliyor ({n} dönem)…|جارٍ التدريب ({n} دورات)…|מתבצע אימון ({n} סבבים)…|در حال آموزش ({n} دوره)…|प्रशिक्षण जारी है ({n} चक्र)…|学習中（{n}エポック）…|학습 중({n} 에포크)…|正在训练（{n} 轮）…',
    'taste.nn_train_done':
      'Training complete ({n} epochs)|Training abgeschlossen ({n} Epochen)|Entraînement terminé ({n} passages)|Entrenamiento completo ({n} épocas)|Addestramento completato ({n} epoche)|Treinamento concluído ({n} épocas)|Training voltooid ({n} rondes)|Ukończono trenowanie ({n} epok)|Обучение завершено (эпох: {n})|Навчання завершено (епох: {n})|Eğitim tamamlandı ({n} dönem)|اكتمل التدريب ({n} دورات)|האימון הושלם ({n} סבבים)|آموزش کامل شد ({n} دوره)|प्रशिक्षण पूरा हुआ ({n} चक्र)|学習が完了しました（{n}エポック）|학습 완료({n} 에포크)|训练完成（{n} 轮）',
    'taste.actions':
      'Profile actions|Profilaktionen|Actions du profil|Acciones del perfil|Azioni del profilo|Ações do perfil|Profielacties|Działania dotyczące profilu|Действия с профилем|Дії з профілем|Profil işlemleri|إجراءات الملف|פעולות בפרופיל|اقدام‌های نمایه|प्रोफ़ाइल की कार्रवाइयाँ|プロファイル操作|프로필 작업|档案操作',
    'cards.views':
      'views|Aufrufe|vues|visualizaciones|visualizzazioni|visualizações|weergaven|wyświetleń|просмотров|переглядів|görüntüleme|مشاهدات|צפיות|بازدید|बार देखा गया|回視聴|회 조회|次观看',
    'cards.like':
      'Like|Gefällt mir|J’aime|Me gusta|Mi piace|Curtir|Vind ik leuk|Lubię to|Нравится|Подобається|Beğen|إعجاب|אהבתי|پسندیدن|पसंद करें|高評価|좋아요|点赞',
    'cards.not_interested':
      'Not interested|Kein Interesse|Pas intéressé|No me interesa|Non mi interessa|Não tenho interesse|Geen interesse|Nie interesuje mnie|Не интересно|Не цікаво|İlgilenmiyorum|غير مهتم|לא מעניין אותי|علاقه‌ای ندارم|दिलचस्पी नहीं है|興味なし|관심 없음|不感兴趣'
  };

  const shared = {
    'search.source.youtube': 'YouTube',
    'search.source.dailymotion': 'Dailymotion',
    'search.source.bilibili': 'Bilibili',
    'search.source.vimeo': 'Vimeo',
    'search.source.peertube': 'PeerTube',
    'search.source.archive': 'Internet Archive',
    'search.source.iptv': 'IPTV',
    'watch.volume_ph': '0–512',
    'watch.playback_error': 'This video could not play here. Try opening it in VLC.',
    'watch.open_vlc': 'Open in VLC'
  };

  const aliases = {
    'channel.playlists': 'nav.playlists',
    'watch.create_playlist': 'playlist.create',
    'watch.playlist_name': 'playlist.create_prompt',
    'sources.title': 'nav.sources',
    'sources.name_ph': 'sources.name',
    'sources.url_ph': 'sources.url',
    'settings.title': 'nav.settings',
    'settings.ui_lang_label': 'settings.ui_lang',
    'taste.title': 'nav.taste',
    'cards.dismiss': 'common.dismiss'
  };

  for (const [key, row] of Object.entries(rows)) {
    const translations = row.split('|');
    if (translations.length !== languages.length) {
      throw new Error('Incorrect translation count for ' + key);
    }
    languages.forEach((language, index) => {
      dictionaries[language][key] = translations[index];
    });
  }

  for (const dictionary of Object.values(dictionaries)) {
    Object.assign(dictionary, shared);
    for (const [key, target] of Object.entries(aliases)) {
      dictionary[key] = dictionary[target];
    }
  }

  window.TUBE_I18N = dictionaries;
})();
