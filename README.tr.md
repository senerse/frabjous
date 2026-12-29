# Frabjous

**Harikalar Diyarı'ndan yaşayan bir masaüstü.** Saat kulesi, iskambil muhafızlar ve Beyaz Tavşan; gökyüzü bulunduğunuz yerin saatine ve havasına göre değişir.

[24 dilde kullanılabilir.](#diller)

**[Son sürümü indirin](https://github.com/senerse/frabjous/releases/latest)**

![Açık bir gecede Frabjous](docs/night.jpg)

Frabjous, Şener Seymenoğlu'ndan Linux kullanıcılarına bir hediyedir ve **tamamen ücretsiz, açık kaynaklı** bir yazılımdır. Dileyen herkes kullanabilir, değiştirebilir ve geliştirebilir: [CONTRIBUTING.md](CONTRIBUTING.md) (İngilizce).

- **Hazırlayan:** Şener Seymenoğlu ([YouTube](https://www.youtube.com/@sener.seymenoglu) · [Instagram](https://www.instagram.com/sener.se/))
- **Hava verisi:** Open-Meteo.com (CC BY 4.0)
- **Lisans:** [MIT](LICENSE)

### Frabjous ne demek?
Frabjous (okunuşu yaklaşık "frebcıs"): harika, neşe dolu. Lewis Carroll'ın "Jabberwocky" şiiri için uydurduğu bir kelime; şiirdeki "O frabjous day! Callooh! Callay!" sevinç çığlığında geçer.

| | |
|---|---|
| ![Balkondaki borazancı](docs/trumpeter.jpg)<br>Balkondaki borazancı | ![Kar ve Kardan Şapkacı](docs/snow.jpg)<br>Kar ve Kardan Şapkacı |
| ![Akşamüstü fırtınası](docs/storm.jpg)<br>Akşamüstü fırtınası | ![Sabah](docs/morning.jpg)<br>Sabah |
| ![Yılbaşı](docs/newyear.jpg)<br>Yılbaşı | ![Cadılar Bayramı](docs/halloween.jpg)<br>Cadılar Bayramı |
| ![Öne gelen parşömen: hava durumu ve takvim](docs/parchment.jpg)<br>Parşömene tıklayınca: hava durumu ve takvim | |

## Kurulum
**Debian, Ubuntu, Linux Mint** ve benzerleri (Python 3.11 veya yenisi): `sudo apt install ./frabjous_2.7.0_all.deb` komutundan sonra Frabjous'u uygulama menüsünden başlatın. Otomatik başlatma, sağ tıkla açılan kendi menüsündedir. Kaldırmak için: `sudo apt remove frabjous`.

**Diğer dağıtımlar**, kaynak klasöründen: Python 3.11 veya yenisi, PyGObject ile GTK 3, librsvg ve libwnck 3 gerekir. Eksik varsa Frabjous bunu söyler ve dağıtımınıza uygun kurulum komutunu gösterir. OpenGL 3.2 yoksa daha sade bir sahne çizilir: saat, sarkaç ve simgeler olur, hava ve ziyaretçiler olmaz.
```bash
git clone https://github.com/senerse/frabjous.git
cd frabjous
./scripts/install.sh              # menü kısayolu, otomatik başlatma, durağan duvar kâğıdı
./scripts/install.sh --uninstall  # bunları kaldırır, eski duvar kâğıdınızı geri koyar
```
`--no-autostart` veya `--no-wallpaper` ile ilgili adım atlanır. Bu yolda yönetici yetkisi gerekmez; ev klasörünüzün dışına hiçbir şey yazılmaz.

**Ekranlar:** Her ekran oranına uyar, resim hiç esnetilmez. Dik ve dar ekranlarda yanlar, geniş ekranlarda yolun alt kısmı kırpılır. Çözünürlük, ölçek ve panel değişikliklerini izler. Birden çok monitörde ana monitörü kaplar.

| Masaüstü | Durum |
|---|---|
| XFCE (X11) | Burada geliştirildi, her gün kullanılıyor |
| Openbox ve benzeri basit X11 pencere yöneticileri | Sanal ekranda açılıp doğru çizdi |
| GNOME, KDE Plasma, Cinnamon, MATE, LXQt, LXDE | Bunlara göre yazıldı ama **henüz denenmedi** |
| Bunların Wayland oturumları | XWayland üzerinden çalışır, **henüz denenmedi**; kesirli ölçekte hafif yumuşak görünebilir |
| Sway, Hyprland gibi döşemeli Wayland masaüstleri | Desteklenmez: pencereyi arkada tutamazlar |

## Canlı sahne
- **Gün döngüsü:** Gerçek güneş/ay konumu ve ay evresi; alacakaranlıkta soluk beliren kraterli ay ve yıldızlar.
- **Yerel hava (anahtarsız):** IP konumu + Open-Meteo (`wttr.in` yedekli). Açık, bulutlu, yağmurlu, fırtınalı, karlı, sisli; geçişler yumuşaktır.
- **Muhafızlar havadan etkilenir:** Karda şapka ve omuzlarında kar birikir, titrer ve nefesleri buharlaşır; yağmurda ıslanırlar; fırtınada mızrak uçlarında elektrik çakar; güneşte zırhları parlar.
- **Sarkaç ve saniye:** Saniye ibresi sarkaca bağlı yürür; ikisi aynı anda hızlanır, tam saniyede birlikte durur.
- **Muhafızlar canlıdır:** Düzensiz aralıklarla göz kırpar, tavşan geçerken onu gözleriyle izlerler; birkaç dakikada bir esner ya da bellerini gererler (parçalı kukla; parçaları `scripts/build_guard_rig.py` üretir).
- **Beyaz Tavşan:** Saat başından 12 saniye önce arka mantarın dibindeki çimenden çıkar, kule dibinde beliren kapıdan girer ve hazne camının ardında kuleye sabit çan ipine asılır. Kısa çan melodisi tam saat başında bir kez çalar.
- **Hava sesleri:** Yağmurda kısık bir yağmur sesi, fırtınada şimşeği uzaklığına göre gecikmeyle izleyen gök gürültüsü. Tam ekran pencerede susar; menüden kapatılabilir.
- **Kardan Şapkacı:** Kar biriktikçe yolun ortasında kardan bir Çılgın Şapkacı yükselir, hava açınca erir. `scripts/build_snow_hatter.py` üretir.
- **Yılbaşı teması:** 15 Aralık – 7 Ocak arasında süslü çam, kemerde çam dalı ve ışık dizileri; 31 Aralık'ta parşömende geri sayım, gece yarısı on dakika havai fişek. Menüden hep açık/kapalı yapılabilir. Süsleri `scripts/build_holiday_assets.py` üretir.
- **Özel gün temaları:** Bilgisayarın saat diliminden ülke bulunur (internete sorulmaz) ve o ülkenin bayramında sahne kendiliğinden süslenir: Türkiye'de Şeker Bayramı (mahya, fenerler, lolipoplar), 23 Nisan (uçurtmalar, rüzgârgülleri, balonlar), 19 Mayıs, 30 Ağustos ve 29 Ekim (kulenin tepesinde dalgalanan bayrak; 30 Ağustos ve 29 Ekim'de saat 21.00'de havai fişek); başka ülkelerde Cadı Bayramı, Paskalya, Ay Yeni Yılı, Diwali ve ulusal günler (kulede o ülkenin bayrağı); birçok ülkede Sevgililer Günü. Flamalar, fenerler, yılbaşı topları, kâğıt kalpler ve boyalı yumurtalar rüzgârda hafifçe sallanan iplere asılır; yapraklar süzülür, örümcek ipinden iner. Menüdeki "Özel Gün Temaları"ndan elle seçilebilir, ülke değiştirilebilir veya kapatılabilir. Aya bağlı bayramların tarihleri 2035'e kadar kayıtlıdır ve resmî ilandan bir gün sapabilir. Süsleri `scripts/build_festival.py` üretir.
- **Borazancı Muhafız:** Sağ tık menüsündeki "Saat Başı Sahnesi" bölümünden seçilirse (varsayılan Beyaz Tavşan), özel günlerde ise kendiliğinden, saat başında tavşan yerine karo muhafız kulenin arkasından dolaşıp saatin sağındaki balkona çıkar, fanfar çalar; borazanından açılan imzalı parşömen ayın tam önünde durur. Aynı bölümdeki "Parşömen Yazısını Değiştir..." ile parşömene en çok 120 karakterlik kendi yazınızı yazabilirsiniz; "Özgün Yazı" düğmesi ilk yazıyı geri getirir. Kendi yazınızı yazmadıysanız parşömen özel günlerde o günü kutlar, örneğin "Mutlu Yıllar!". Balkon korkuluğunun ucunda oturan sırıtan kedi o gelirken çatıya kaçar, o içeri girince yerine döner; yağmurda kuleye girer, arada kafasını çıkarıp havaya bakar, yağmur dinince balkona geri döner; ara sıra da gövdesi silinir, geriye yalnızca sırıtışı kalır. Parçalarını `scripts/build_herald.py`, balkonu `scripts/build_balcony.py`, kediyi `scripts/build_cat.py` üretir.
- **Çan sesleri:** Antika ayaklı saat (varsayılan), şömine saati, guguklu saat, borulu kapı çanı, müzik kutusu, klasik ding-dong, katedral, kristal, Westminster. Saati gongla sayma isteğe bağlıdır (varsayılan kapalı).
- **Parşömen:** Tarih, hava simgesi, sıcaklık, durum, şehir ve saat. Tıklanınca kuleden kopup büyüyerek öne gelir; önümüzdeki 24 saatin ve yedi günün hava durumunu, ülkenizin özel günleriyle birlikte takvimi gösterir.
- **Masaüstü simgeleri:** `~/Desktop`, Ev, Çöp ve bağlı birimler. Boş yerden sürükleyerek ya da Ctrl ile tıklayarak birden çok simge seçilir; seçilenler birlikte taşınır, açılır, kopyalanır ve çöpe atılır.
- **Bilgisayarı yormaz:** Bir pencere sahneyi tamamen örttüğünde veya ekran kilitlendiğinde çizim saniyede bir kareye düşer; pilde yarı hızda çalışır, zayıf ekran kartında kendiliğinden yavaşlar.
- **Güvenli başlatıcılar:** Masaüstündeki güvenilir işaretli olmayan başlatıcılar çalışmadan önce sorar.

### Diller
Almanca, Arapça, Çekçe, Çince (Basitleştirilmiş ve Geleneksel), Endonezce, Felemenkçe, Fransızca, Hintçe, İngilizce, İspanyolca, İsveççe, İtalyanca, Japonca, Korece, Lehçe, Macarca, Portekizce, Romence, Rusça, Türkçe, Ukraynaca, Vietnamca ve Yunanca.

Frabjous bilgisayarın dilinde açılır; o dilde çeviri yoksa İngilizce kullanılır. Dil sağ tık menüsünden değiştirilebilir. İngilizce ve Türkçe dışındaki çeviriler Claude'un yardımıyla yazıldı ve henüz ana dili o olan biri tarafından okunmadı; düzeltmelere açığız. [Düzeltmek veya yeni dil eklemek](CONTRIBUTING.md#add-a-language) için tek dosya yeter. Çince, Japonca ve Korece için bu harfleri içeren bir yazı tipi gerekir, örneğin `fonts-noto-cjk`.

Ayarlar ve saat başı sahnelerini hemen deneme seçenekleri sağ tık menüsündedir.

```bash
bin/frabjous --replace            # başlat / yeniden başlat
bin/frabjous --replace --rabbit   # açılışta tavşan sahnesini oynat
bin/frabjous --render-gl-preview out.png --time-mode night --weather-mode snow
bin/frabjous --render-gl-preview out.png --preview-rabbit=-9,-6,0   # sahneden kareler
```

## Sahne varlıklarını yeniden üretme
`assets/` altındaki maske ve plakalar hazır gelir. Kaynak görsel değişirse
(`numpy`, `opencv-python-headless`, `pymatting` gerekir):
```bash
python3 scripts/build_scene_assets.py
```

## Test
```bash
python3 -B -m unittest discover -s tests -v
```

## Gizlilik
Yerel havayı göstermek için `ipwho.is` hizmetine internet adresinizin yaklaşık konumu, `open-meteo.com` hizmetine de oranın havası (konum yaklaşık bir kilometreye yuvarlanarak) sorulur; olmazsa `wttr.in` kullanılır. Bu hizmetler, her internet sitesi gibi internet adresinizi görür. Son hava bilgisi `~/.cache/frabjous` içinde tutulur. Frabjous başka hiçbir şey göndermez ve izleme yapmaz.

## Kaynaklar ve hukuki notlar
- **Nasıl yapıldı:** Frabjous'u Şener Seymenoğlu hayal etti, yönlendirdi ve gerçek bir masaüstünde denedi. Ana görsel Gemini ile üretildi, kod Claude'un yardımıyla yazıldı.
- **Hava verisi:** [Open-Meteo.com (CC BY 4.0)](https://open-meteo.com/). Ücretsiz hizmeti ticari olmayan kullanım içindir. Kod MIT lisanslıdır; ancak Frabjous'u veya kendi sürümünüzü ticari kullanacaksanız hava ve konum hizmetleriyle ayrıca anlaşmanız gerekir.
- **Karakterler:** Lewis Carroll'ın kamu malı olan Alice kitaplarından ve John Tenniel'in 1865 tarihli çizimlerinden esinlenilmiştir. Frabjous bağımsız bir çalışmadır; hiçbir film stüdyosu, yayınevi veya şirketle bağlantısı ya da onların onayı yoktur. Ürün ve hizmet adları yalnızca neyin kullanıldığını belirtmek için geçer.
- **Görseller ve sesler:** Ana görsel bir yapay zekâ görsel aracıyla üretilmiştir. Süsleri ve figürlerin çoğunu bu depodaki betikler çizer, bütün sesleri kod üretir. `assets/flags` içindeki ülke bayrakları, [country-flags](https://github.com/hampusborgos/country-flags) derlemesinden alınan, Wikimedia Commons kaynaklı kamu malı çizimlerdir. Bunların dışında dışarıdan alınmış resim, ses kaydı veya yazı tipi yoktur.
- **Garanti yoktur:** Yazılım, [lisansta](LICENSE) belirtildiği gibi "olduğu gibi" sunulur.
