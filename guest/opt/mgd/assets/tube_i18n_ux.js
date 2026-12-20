(function () {
  'use strict';
  // UX strings (appearance, shortcuts, mini-player) for the 18 UI languages.
  // Order: en de fr es it pt nl pl ru uk tr ar he fa hi ja ko zh
  const languages = 'en de fr es it pt nl pl ru uk tr ar he fa hi ja ko zh'.split(' ');
  const rows = {
    'home.documentary': 'Documentary|Dokumentation|Documentaires|Documentales|Documentari|Documentários|Documentaires|Dokumenty|Документальное|Документальне|Belgesel|وثائقي|דוקומנטרי|مستند|वृत्तचित्र|ドキュメンタリー|다큐멘터리|纪录片',
    'home.quick': 'Quick watches|Kurz & knapp|Vidéos courtes|Vídeos cortos|Video brevi|Vídeos curtos|Korte video’s|Krótkie filmy|Короткие видео|Короткі відео|Kısa videolar|فيديوهات قصيرة|סרטונים קצרים|ویدیوهای کوتاه|छोटे वीडियो|短い動画|짧은 영상|短视频',
    'settings.appearance': 'Appearance|Darstellung|Apparence|Apariencia|Aspetto|Aparência|Weergave|Wygląd|Оформление|Оформлення|Görünüm|المظهر|מראה|ظاهر|दिखावट|外観|화면 설정|外观',
    'settings.preview': 'Play a muted preview when hovering a video|Beim Überfahren eine stumme Vorschau abspielen|Lire un aperçu muet au survol d’une vidéo|Reproducir una vista previa sin sonido al pasar el cursor|Riproduci un’anteprima muta al passaggio del mouse|Reproduzir uma prévia sem som ao passar o cursor|Speel een stille voorvertoning af bij hoveren|Odtwarzaj wyciszony podgląd po najechaniu na film|Воспроизводить беззвучный предпросмотр при наведении|Відтворювати беззвучний попередній перегляд при наведенні|Üzerine gelince sessiz önizleme oynat|تشغيل معاينة صامتة عند تمرير المؤشر على الفيديو|הפעל תצוגה מקדימה אילמת במעבר עכבר על סרטון|هنگام قرار گرفتن نشانگر روی ویدیو، پیش‌نمایش بی‌صدا پخش شود|वीडियो पर कर्सर ले जाने पर बिना आवाज़ का पूर्वावलोकन चलाएँ|動画にカーソルを重ねると音なしでプレビュー再生|동영상에 마우스를 올리면 소리 없는 미리보기 재생|悬停在视频上时播放静音预览',
    'settings.glow': 'Glow accents|Leuchtakzente|Accents lumineux|Acentos luminosos|Accenti luminosi|Realces luminosos|Gloei-accenten|Podświetlenia|Светящиеся акценты|Світлові акценти|Parlama vurguları|لمسات متوهجة|הדגשות זוהרות|تأکیدهای درخشان|चमकदार उभार|発光アクセント|글로우 효과|发光强调',
    'settings.density': 'Grid density|Rasterdichte|Densité de la grille|Densidad de la cuadrícula|Densità della griglia|Densidade da grade|Rasterdichtheid|Gęstość siatki|Плотность сетки|Щільність сітки|Izgara yoğunluğu|كثافة الشبكة|צפיפות הרשת|تراکم شبکه|ग्रिड घनत्व|グリッド密度|그리드 밀도|网格密度',
    'settings.density.compact': 'Compact|Kompakt|Compacte|Compacta|Compatta|Compacta|Compact|Zwarta|Компактная|Компактна|Sıkı|مضغوطة|צפופה|فشرده|सघन|コンパクト|촘촘하게|紧凑',
    'settings.density.comfortable': 'Comfortable|Normal|Confortable|Cómoda|Comoda|Confortável|Comfortabel|Wygodna|Стандартная|Стандартна|Rahat|مريحة|רגילה|راحت|आरामदायक|標準|보통|舒适',
    'settings.density.large': 'Large|Groß|Grande|Grande|Grande|Grande|Groot|Duża|Крупная|Велика|Geniş|كبيرة|גדולה|بزرگ|बड़ी|大|크게|大',
    'nav.toggle': 'Toggle sidebar|Seitenleiste ein-/ausklappen|Afficher/masquer le menu|Mostrar u ocultar el menú lateral|Mostra o nascondi la barra laterale|Mostrar ou ocultar a barra lateral|Zijbalk in-/uitklappen|Pokaż lub ukryj panel boczny|Показать или скрыть боковую панель|Показати або сховати бічну панель|Kenar çubuğunu aç/kapat|إظهار الشريط الجانبي أو إخفاؤه|הצג או הסתר סרגל צד|نمایش یا پنهان کردن نوار کناری|साइडबार दिखाएँ/छिपाएँ|サイドバーの表示切り替え|사이드바 열기/닫기|切换侧边栏',
    'shortcuts.title': 'Keyboard shortcuts|Tastenkürzel|Raccourcis clavier|Atajos de teclado|Scorciatoie da tastiera|Atalhos de teclado|Sneltoetsen|Skróty klawiszowe|Горячие клавиши|Гарячі клавіші|Klavye kısayolları|اختصارات لوحة المفاتيح|קיצורי מקלדת|میان‌برهای صفحه‌کلید|कीबोर्ड शॉर्टकट|キーボードショートカット|키보드 단축키|键盘快捷键',
    'shortcuts.search': 'Focus search|Suche fokussieren|Aller à la recherche|Ir a la búsqueda|Vai alla ricerca|Ir para a pesquisa|Naar zoeken|Przejdź do wyszukiwania|К поиску|До пошуку|Aramaya git|الانتقال إلى البحث|עבור לחיפוש|رفتن به جستجو|खोज पर जाएँ|検索に移動|검색으로 이동|转到搜索',
    'shortcuts.move': 'Next / previous video|Nächstes / vorheriges Video|Vidéo suivante / précédente|Vídeo siguiente / anterior|Video successivo / precedente|Próximo vídeo / anterior|Volgende / vorige video|Następny / poprzedni film|Следующее / предыдущее видео|Наступне / попереднє відео|Sonraki / önceki video|الفيديو التالي / السابق|סרטון הבא / הקודם|ویدیوی بعدی / قبلی|अगला / पिछला वीडियो|次の動画 / 前の動画|다음 / 이전 동영상|下一个 / 上一个视频',
    'shortcuts.open': 'Open video|Video öffnen|Ouvrir la vidéo|Abrir el vídeo|Apri il video|Abrir o vídeo|Video openen|Otwórz film|Открыть видео|Відкрити відео|Videoyu aç|فتح الفيديو|פתח סרטון|باز کردن ویدیو|वीडियो खोलें|動画を開く|동영상 열기|打开视频',
    'shortcuts.play': 'Play / pause|Wiedergabe / Pause|Lecture / pause|Reproducir / pausar|Riproduci / pausa|Reproduzir / pausar|Afspelen / pauzeren|Odtwórz / wstrzymaj|Воспроизведение / пауза|Відтворення / пауза|Oynat / duraklat|تشغيل / إيقاف مؤقت|הפעל / השהה|پخش / توقف|चलाएँ / रोकें|再生 / 一時停止|재생 / 일시정지|播放 / 暂停',
    'shortcuts.seek': 'Seek back / forward|Zurück- / vorspulen|Reculer / avancer|Retroceder / avanzar|Indietro / avanti|Voltar / avançar|Terug- / vooruitspoelen|Przewiń wstecz / do przodu|Перемотка назад / вперёд|Перемотування назад / вперед|Geri / ileri sar|رجوع / تقديم|הרץ אחורה / קדימה|عقب / جلو بردن|पीछे / आगे करें|巻き戻し / 早送り|뒤로 / 앞으로 건너뛰기|快退 / 快进',
    'shortcuts.fullscreen': 'Fullscreen|Vollbild|Plein écran|Pantalla completa|Schermo intero|Tela cheia|Volledig scherm|Pełny ekran|Полный экран|Повний екран|Tam ekran|ملء الشاشة|מסך מלא|تمام‌صفحه|फ़ुलस्क्रीन|全画面|전체 화면|全屏',
    'shortcuts.theater': 'Theater mode|Kinomodus|Mode cinéma|Modo cine|Modalità cinema|Modo cinema|Theatermodus|Tryb kinowy|Широкий режим|Широкий режим|Sinema modu|وضع المسرح|מצב קולנוע|حالت سینمایی|थिएटर मोड|シアターモード|극장 모드|影院模式',
    'shortcuts.mute': 'Mute|Stummschalten|Couper le son|Silenciar|Disattiva audio|Silenciar|Dempen|Wycisz|Без звука|Вимкнути звук|Sessiz|كتم الصوت|השתק|بی‌صدا|म्यूट|ミュート|음소거|静音',
    'shortcuts.mini': 'Mini-player|Miniplayer|Mini-lecteur|Minirreproductor|Mini-player|Mini-player|Mini-speler|Miniodtwarzacz|Мини-плеер|Міні-програвач|Mini oynatıcı|المشغّل المصغّر|נגן מוקטן|پخش‌کنندهٔ کوچک|मिनी प्लेयर|ミニプレーヤー|미니 플레이어|迷你播放器',
    'shortcuts.sidebar': 'Sidebar|Seitenleiste|Menu latéral|Menú lateral|Barra laterale|Barra lateral|Zijbalk|Panel boczny|Боковая панель|Бічна панель|Kenar çubuğu|الشريط الجانبي|סרגל צד|نوار کناری|साइडबार|サイドバー|사이드바|侧边栏',
    'shortcuts.help': 'This help|Diese Hilfe|Cette aide|Esta ayuda|Questa guida|Esta ajuda|Deze hulp|Ta pomoc|Эта справка|Ця довідка|Bu yardım|هذه المساعدة|עזרה זו|این راهنما|यह सहायता|このヘルプ|이 도움말|此帮助',
    'watch.theater': 'Theater mode|Kinomodus|Mode cinéma|Modo cine|Modalità cinema|Modo cinema|Theatermodus|Tryb kinowy|Широкий режим|Широкий режим|Sinema modu|وضع المسرح|מצב קולנוע|حالت سینمایی|थिएटर मोड|シアターモード|극장 모드|影院模式',
    'mini.expand': 'Expand|Erweitern|Agrandir|Ampliar|Espandi|Expandir|Uitvouwen|Rozwiń|Развернуть|Розгорнути|Genişlet|توسيع|הרחב|بزرگ کردن|बड़ा करें|拡大|확대|展开',
    'mini.close': 'Close|Schließen|Fermer|Cerrar|Chiudi|Fechar|Sluiten|Zamknij|Закрыть|Закрити|Kapat|إغلاق|סגור|بستن|बंद करें|閉じる|닫기|关闭'
  };

  const dictionaries = window.TUBE_I18N || (window.TUBE_I18N = {});
  for (const [key, row] of Object.entries(rows)) {
    const translations = row.split('|');
    if (translations.length !== languages.length) {
      throw new Error('Incorrect translation count for ' + key);
    }
    languages.forEach((language, index) => {
      (dictionaries[language] || (dictionaries[language] = {}))[key] = translations[index];
    });
  }
})();
