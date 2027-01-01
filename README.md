# ACS Subtitle Studio

Windows 11 PC එකේ movie හෝ episode සඳහා Sinhala SRT එකක් හදන්න, දැනට තියෙන SRT එකක් Auto Sync කරන්න සහ play කරන ගමන් timing හා text හදන්න පුළුවන් local app එකක්.

## Windows 11 x64 සඳහා Studio ලබාගන්න

**[Setup එක බාගන්න](https://github.com/Shenith2003/ACS-Subtitle-Studio/releases/latest/download/ACS-Subtitle-Studio-Setup.exe)** · **[Portable EXE එක බාගන්න](https://github.com/Shenith2003/ACS-Subtitle-Studio/releases/latest/download/ACS-Subtitle-Studio.exe)**

Files දෙකෙන් එකක් තෝරන්න. දෙකේම Python, FFmpeg, ffprobe සහ editor එක ඇතුළත්. Project folder එකක්, GitHub account එකක් හෝ token එකක් අවශ්‍ය නැහැ. PC එකේ [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) තියෙන්න ඕන.

### Setup එකෙන් install කරන්න

1. **ACS-Subtitle-Studio-Setup.exe** double-click කරන්න. දැනට sign in වෙලා තියෙන Windows account එකට Studio install වෙනවා. සාමාන්‍යයෙන් Administrator අවසර අවශ්‍ය නැහැ.
2. Install කරන folder එක තෝරන්න. පෙරනිමිය `%LOCALAPPDATA%\Programs\ACS Subtitle Studio` යි. Desktop shortcut එකක් ඕන නම් **Create a desktop shortcut** තෝරන්න. ඒ නමින් දැනටමත් shortcut එකක් තියෙනවා නම් එය වෙනස් වෙන්නේ නැහැ.
3. **Install** සහ **Finish** ඔබන්න. පසුව Start menu එකේ **ACS Subtitle Studio** හරහා විවෘත කරන්න. WebView2 නැති PC එකක Setup එක අවසානයේ Microsoft download page එකට යන්න පුළුවන්.

ඉවත් කරන්න **Settings → Apps → Installed apps → ACS Subtitle Studio → Uninstall** භාවිතා කරන්න. Videos, SRT files සහ Portable EXE එකත් භාවිතා කරන AI models තබාගන්නවා.

### Portable EXE එකෙන් open කරන්න

**ACS-Subtitle-Studio.exe** එක පමණක් ඔයාට files ලියන්න පුළුවන් folder එකකට copy කරලා double-click කරන්න. Open කරන විට තාවකාලික files සූදානම් වෙන්න තත්පර කිහිපයක් ගත වෙනවා.

## පළමු වතාවේ AI models බාගැනීම

Studio එක මුලින්ම ඇරෙන විට **AI models 6ම** එකින් එක පසුබිමේ download වෙනවා. අලුත් PC එකකට **4.54 GB** පමණ data අවශ්‍යයි. Models සහ තාවකාලික files සඳහා Windows drive එකේ අමතර ඉඩ තබාගන්න. කලින් බාගත් models නැවත භාවිතා කරනවා.

- ඉහළින් මුළු ප්‍රගතිය, බාගත් ප්‍රමාණය සහ සූදානම් models ගණන පෙන්වනවා. **Details** යටතේ එක් එක් model එකේ ප්‍රගතිය බලන්න. Panel එක වහලා නම් **Models** ඔබන්න.
- **Pause** සහ **Resume** මගින් download එක පාලනය කරන්න. Internet නැති වුණොත් නැවත සම්බන්ධ වී **Retry** ඔබන්න. App එක වසා නැවත ඇරියත් ඉතිරි files බාගැනීම ස්වයංක්‍රීයව ඇරඹෙනවා. Server එක ඉඩ දෙන විට බාගැනීම නතර වූ තැනින්ම දිගටම යනවා.
- Generate Sinhala, Auto Sync හෝ Batch job එකක් පටන් ගත්තොත් එයට අවශ්‍ය models මුලින්ම බාගන්නවා. Job එක අවසන් වූ පසු අනෙක් downloads නැවත ඇරඹෙනවා.
- **6 of 6 ready** පෙන්වූ පසු EXE එකෙන් offline වැඩ කරන්න පුළුවන්. වෙනත් PC එකකට offline ගෙනියන්න EXE එකත් `%LOCALAPPDATA%\ACS-Subtitle-Studio\models` folder එකත් copy කරන්න. ඒ PC එකේත් models එම ස්ථානයේම තබන්න.

## වෙනත් PC එකක Automatic Updates

`v1.0.3` හෝ ඊට පරණ EXE එකක් තියෙනවා නම් [අලුත්ම release එක](https://github.com/Shenith2003/ACS-Subtitle-Studio/releases/latest) එක වතාවක් copy කරන්න. EXE එක තබන්නෙ ඔයාට files ලියන්න පුළුවන් folder එකකයි. අලුත් EXE එක කලින් save කළ GitHub token කියවන්නේ නැහැ.

1. Install කරපු Studio එක හෝ portable EXE එක අරින්න. GitHub එකේ අලුත් stable release එකක් තියෙනවා නම් ඒක පසුබිමේ download වෙනවා. හැම update එකටම Setup එක නැවත run කරන්න අවශ්‍ය නැහැ.
2. **Updates** තුළින් download එකේ ප්‍රගතිය සහ දැනට තියෙන version එක බලන්න පුළුවන්. Download එකේ ප්‍රමාණය සහ SHA-256 අගය තහවුරු කළාම **Ready to install** පෙන්වනවා.
3. වැඩ අවසන් කරලා වෙනස්කම් save කළාට පස්සේ Studio එක වහන්න. ඊළඟ වතාවේ ඒ EXE එකම අලුත් version එකෙන් ඇරෙනවා.

**Updates → Automatically download updates** මගින් updates නවත්වන්න හෝ නැවත සක්‍රිය කරන්න පුළුවන්. කලින් updates නවත්වලා තිබුණා නම් ඒ තේරීම එහෙමම තියෙනවා. **Check now** ඕනෑම වෙලාවක භාවිතා කරන්න පුළුවන්.

Download එක අතරමග වහලා දැම්මොත් ඊළඟ වතාවේ නැවත උත්සාහ කරනවා. Offline වුණත් Studio එක ඇරෙනවා. කලින් EXE එකේ තාවකාලික backup එක ඊළඟ ආරම්භයේදී පිරිසිදු කරනවා.

## Project folder එකෙන් open කරන්න

1. ZIP එක සම්පූර්ණයෙන් extract කරලා **Start-ACS-Studio.cmd** double-click කරන්න. Studio එක වෙනම Windows desktop window එකක ඇරෙනවා. පළමු වතාවේදී desktop එකට අවශ්‍ය pywebview package එක install කරන්න internet අවශ්‍යයි. Setup එකෙන් පස්සේ console එක ඉබේම වැහෙනවා.
2. **Open video** ඔබලා MP4, MKV හෝ වෙනත් video එකක් තෝරන්න. PC එකේ තියෙනවා නම් picker එක F:\Download IDM folder එකෙන් පටන් ගන්නවා.
3. **Audio track** එකෙන් අවශ්‍ය dubbed හෝ original track එක තෝරන්න. Video එක play වෙන්නේ නැත්නම් හෝ තෝරපු audio track එක අහන්න ඕන නම් **Compatible preview** ඔබන්න. ඒකට FFmpeg එක temporary MP4 preview එකක් හදනවා.

Desktop window එකට Microsoft Edge WebView2 Runtime අවශ්‍යයි. Video එකක් කෙළින්ම ඇරගන්න ඒ file එක **Start-ACS-Studio.cmd** උඩට drag කරන්න. පරීක්ෂණ සඳහා local server එක විතරක් අවශ්‍ය නම් `Start-ACS-Studio.cmd --no-browser` භාවිතා කරන්න.

Python 3.11 හෝ 3.12 (64-bit), pip, Tcl/Tk සහ FFmpeg සමඟ එන ffprobe අවශ්‍යයි. දැනට තියෙන FFmpeg installation එක PATH එකෙන් භාවිතා කරනවා. FFmpeg folder එක PATH එකේ නැත්නම් ffmpeg.exe සහ ffprobe.exe launcher එක ළඟ තියන්න. Python install කරන්න ඕන නම් Windows installer එකෙන් pip සහ Tcl/Tk තෝරන්න. [Python Windows downloads](https://www.python.org/downloads/windows/)

Source එකෙන් දුවන විට පළමු AI run එකේදී අවශ්‍ය Python packages install වෙනවා. Models බාගැනීම editor එක ඇරෙන විට පටන් ගන්නවා. Video, audio සහ subtitle file processing PC එකේම සිදු වෙනවා. 8 GB RAM PC එකකට මුලින් **Small · balanced** භාවිතා කරන්න. වේගය අවශ්‍ය නම් **Base · faster** තෝරන්න. දිග movie එකක් process වෙන්න ගතවන කාලය CPU එකට අනුව වෙනස් වෙනවා.

## Video එකෙන් Sinhala SRT එකක් හදන්න

1. **Generate Sinhala** tab එකේ **Source language** යටතේ **Auto detect**, **Multi-Language Auto Detect** හෝ දන්නා භාෂාව තෝරන්න.
2. **Sinhala translation** එකට **Compact** හෝ **Detailed** තෝරන්න. 8 GB RAM PC එකකට **Compact** එකෙන් පටන් ගන්න. **Detailed** model එකේ පළමු download එක 3 GB පමණයි. Sample test එකේ ඒ mode එකට 5 GB පමණ RAM අවශ්‍ය වුණා. **Generate Sinhala SRT** ඔබද්දී app එක කතා කරන වචනවල timestamps එකෙන් cues හදලා Sinhala dialogue එක පරිවර්තනය කරනවා.
3. **Save generated SRT beside the video** තෝරා තිබුණොත් result එක video folder එකටම UTF‑8 SRT එකක් ලෙස save වෙනවා. මුලින් video එකේ basename එක යොදාගන්නවා. ඒ නම දැනට භාවිතයේ නම් .si.srt suffix එක යොදාගන්නවා.
4. List එකේ cue එක click කරලා text වෙනස් කර **Apply text** ඔබන්න. **Save SRT** එකෙන් reviewed version එක save කරන්න.

### කතා කරන සිංහලෙන් දෙබස් හදන හැටි

**Generate Sinhala** එකේ **Compact** තෝරද්දී එකම දෙබසට පරිවර්තන කිහිපයක් හදලා කතාවේ අර්ථයට සමීප, කටවහරට ගැළපෙන පේළිය තෝරනවා. වෙනත් භාෂාවලදී හැකි විට කෙළින්ම සිංහලට හරවපු පේළියත් English හරහා ලැබුණු පේළියත් සසඳනවා. උදාහරණයක් විදිහට ටිකට් කොහේද කියලා ඇහුවම ඊළඟ දෙබසේ “they” කියන්නේ කවුරු ගැනද, මොනවා ගැනද කියලා කලින් ප්‍රශ්නයෙන් බලනවා. කෙටි දෙබසක වචන හරිහැටි ඇහිලා නැත්නම් ඒ කොටස හෙමින් නැවත අහලා මුල් වෙලාවට ගළපනවා.

අර්ථය සසඳන්න Auto Sync එකේ භාවිත කරන E5 model එකම යොදාගන්නවා. Compact එකේ වෙනත් භාෂාවලටත් English සිට Sinhala වලට හරවන model එක අවශ්‍ය වෙන්න පුළුවන්. මේ පරීක්ෂා නිසා කලින්ට වඩා කාලය ගත වෙන්න පුළුවන්. දෙබස් PC එකේම පරිවර්තනය වෙනවා.

**◇** තියෙන පේළියක් තෝරලා **Edit cue** යටින් හඳුනාගත් දෙබස සහ නැවත බලන්න හේතුව කියවන්න. **Jump to cue** ඔබලා අදාළ කොටස අහන්න. නම්, ගණන්, වේලාවන් සහ “එපා” වගේ වචන නැවත බලන්න. ශබ්දය පැහැදිලි නැති විට හෝ භාෂා මාරු වෙන විට සලකුණක් නැති පේළියකත් වැරදි තියෙන්න පුළුවන්. **Apply text** ඔබලා පසුව **Save SRT** එකෙන් සංස්කරණය කළ පිටපත save කරන්න.

## එකම audio track එකේ භාෂා මාරු වෙන විට

**Source language → Multi-Language Auto Detect** තෝරන්න. උදාහරණයක් විදිහට එක චරිතයක් English වලින් කතා කරලා තවත් කෙනෙක් Spanish වලින් උත්තර දෙනවා නම් දෙබස් දෙක වෙන වෙනම හඳුනාගන්නවා. විරාම අනුව කතාව වෙන් කරන නිසා සාමාන්‍ය **Auto detect** එකට වඩා කාලය ගත වෙනවා. ඉතා කෙටි උත්තර, එකම වාක්‍යය ඇතුළේ භාෂාව මාරු වීම සහ එකවර කතා කරන හඬවල් මඟ හැරෙන්න පුළුවන්.

- **Generate Sinhala** එකේ තෝරාගත් track එක පුරාම දෙබස් හඳුනාගෙන Sinhala වලට පරිවර්තනය කරනවා. Sinhala කියලා හඳුනාගත් කොටස් කෙළින්ම යොදාගන්නවා. **Compact** එකේදී එක් වරකට එක translation model එකක් පමණක් භාවිත කරනවා.
- **Auto Sync** සහ **Batch Sync** වලදී දැනට තියෙන Sinhala SRT එකේ වචන එලෙසම තියාගෙන timing හදනවා. **Dialogue anchors** දිගු වීඩියෝවල තෝරාගත් කොටස් පමණක් පරීක්ෂා කරනවා. මුළු වීඩියෝවේම භාෂා පරීක්ෂා කරන්න **Match every cue** තෝරන්න. **Speech timing only** එකේදී භාෂා හඳුනාගැනීම අක්‍රියයි.
- **Batch Sync** එකේ **Source language** වෙනම තෝරන්න. එක් එක් episode එකේ default audio track එක වෙන වෙනම පරීක්ෂා කරනවා. ප්‍රතිඵල ලැයිස්තුවේ හඳුනාගත් භාෂා පෙන්වනවා. **Open in editor** එකෙන් අදාළ පේළි බලන්න.

Cue එක ළඟ **EN**, **ES** වගේ සලකුණට mouse එක ගෙන ගියොත් හඳුනාගත් භාෂාව සහ විශ්වාස මට්ටම පෙනෙනවා. **?** ඇති තැන් අහලා බලන්න. භාෂාව නිවැරදිව හඳුනාගත්තත් පරිවර්තනයේ වැරදි තියෙන්න පුළුවන්. Sync කරද්දී කතාවට ගළපන්න බැරි පේළිවල භාෂාව හිස්ව තබනවා. මේ සලකුණු editor එකේ පමණක් පෙනෙනවා. Save කරන SRT එකට ඒවා ඇතුළත් වෙන්නේ නැහැ.

## දැනට තියෙන SRT එකක් Auto Sync කරන්න

1. වීඩියෝව සහ **Open SRT** හරහා Sinhala SRT එක විවෘත කරන්න.
2. **Check and sync SRT** ඔබන්න. file දෙකම open කළ ගමන් check කරන්න **Check automatically when files are opened** තෝරන්න.

| Method | කරන්නේ මොකක්ද |
| --- | --- |
| **Dialogue anchors** | මුළු audio track එකේ කතා කරන තැන් පරීක්ෂා කර, වීඩියෝවේ තැන් කිහිපයක හඳුනාගත් දෙබස් SRT එකට match කරනවා. මුළු SRT එකේ delay සහ drift හදන්න මේකෙන් පටන් ගන්න. |
| **Match every cue** | වීඩියෝව පුරා speech recognition කරලා විශ්වාසයෙන් match වෙන cues වල start සහ end තනි තනිව හදනවා. |
| **Speech timing only** | කතා කරන තැන්වලට අනුව overall delay සහ සාමාන්‍ය frame-rate drift check කරනවා. |

**Review** පෙන්නුවොත් preview එකේ timing අහලා match කරන්න. වෙනස් scene cuts තියෙන තැනකට **Selected cue onward** තෝරා shift කරන්න.

## Season එකම Batch Sync කරන්න

1. උඩ තියෙන **Batch Sync** ඔබන්න. **Video folder** එකට season එකේ videos තියෙන folder එක තෝරන්න. Folder path එක paste කරන්නත් පුළුවන්.
2. SRT files ඒ folder එකේම හෝ ඒක ඇතුළේ subfolder එකක තියෙනවා නම් **SRT folder** හිස්ව තබන්න. වෙන තැනක තියෙනවා නම් ඒ folder එක තෝරන්න.
3. **Scan folders** ඔබන්න. `S01E02`, `1x02`, `Season 1 Episode 2` වගේ episode අංක අනුව වෙනස් release නම් තියෙන files ගළපනවා. උදාහරණයක් විදිහට `Journey.S01E02.1080p.mkv` සහ `Journey.1x02.WEB.si.srt` එකට ගැළපෙනවා.
4. ලැයිස්තුව බලන්න. එකම නම තියෙන SRT එකට ප්‍රමුඛතාව ලැබෙනවා. ගැළපීම් කිහිපයක් තියෙන විට **Subtitle file** යටින් අවශ්‍ය එක තෝරන්න. තීරණය කරන්න බැරි ඒවා සහ SRT නැති ඒවා ස්වයංක්‍රීයව තෝරන්නේ නැහැ. එකම SRT එක episodes දෙකකට යොදන්න බැහැ.
5. **Matching method** තෝරලා **Sync selected** ඔබන්න. Episode අනුපිළිවෙළට එක වරකට එක බැගින්, ඒ video එකේ default audio track එක භාවිත කරලා Auto Sync කරනවා. වෙනත් audio track එකක් අවශ්‍ය නම් ඒ episode එක තනිව Auto Sync කරන්න.

සාර්ථක ප්‍රතිඵල video එක ළඟම `Journey.S01E02.1080p.synced.srt` වගේ UTF-8 files විදිහට save වෙනවා. කලින් result එකක් තිබුණොත් `.synced.2.srt` වගේ අලුත් නමක් ලැබෙනවා. මුල් SRT එක වෙනස් වෙන්නේ නැහැ. නැවත scan කරද්දී මේ results තෝරන්නේ නැහැ.

Timing ගැන විශ්වාසයක් නැත්නම් **Review** පෙන්වනවා. **No file saved** නම් queue එක ඉවර වුණාම **Open in editor** ඔබලා ඒ episode එක අතින් හදන්න. **Failed** වුණු episode එකක් නිසා අනෙක් ඒවා නතර වෙන්නේ නැහැ. **Cancel batch** කළොත් එතෙක් save කළ files ඉතිරි වෙනවා. Queue එක අවසන් වනතුරු Studio එක open තියාගන්න. Window එක minimize කරන්න පුළුවන්.

## වීඩියෝව play කරන ගමන් හදන්න

- **[** සහ **]** යතුරු වලින් subtitle එක 0.1s කලින් හෝ පස්සට ගෙනියන්න. **Shift** එක්ක ඒ යතුරු ඔබලා 1s බැගින් වෙනස් කරන්න.
- දෙබස පටන් ගන්න තැන pause කරලා, cue එක තෝරලා **Set point 1** ඔබන්න. දෙවැනි දෙබසකදී **Set point 2** යොදාගෙන drift එක හදාගන්න.
- **Save SRT** හෝ **Download SRT** ඔබලා Windows dialog එකෙන් file එක save කරන තැන තෝරන්න.
- වෙනස්කම් save කළාට පස්සේ **Exit** හෝ window එකේ **×** ඔබන්න. Job එකක් තවමත් ක්‍රියාත්මක නම් ඒක නවත්වන්න කලින් තහවුරු කරන්න අහනවා. වැඩේ දිගටම කරගෙන යන්න **Cancel** තෝරන්න.

## Windows EXE එක නැවත build කරන්න

GitHub එකේ `main` branch එකට push කළ විට [Windows release](https://github.com/Shenith2003/ACS-Subtitle-Studio/actions/workflows/windows-release.yml) workflow එක portable EXE එකත් ඒකම ඇතුළත් Setup එකත් හදනවා. Install, shortcuts, uninstall සහ අනෙක් tests සමත් වූ පසු GitHub එකට upload කළ files දෙකේම ප්‍රමාණ සහ SHA-256 අගයන් පරීක්ෂා කරලා release එක publish කරනවා. අසාර්ථක වුණොත් Actions එකේ ඒ run එකේ log බලලා **Re-run failed jobs** භාවිතා කරන්න පුළුවන්.

මේ workspace එකේ desktop EXE එක සඳහා local Git config තුළ `acs.desktopPath` සහ `acs.desktopDigest` සකසා තියෙනවා. මෙහි `main` එකට commit කළාම post-commit hook එක GitHub release එක පළ වෙනතුරු පැයක් දක්වා රැඳී ඉඳලා ඒ version එක download කරනවා. අලුත් EXE එක සහ කලින් EXE එක පරීක්ෂා කරලා, app එක විවෘතව තිබුණොත් වැහෙනකම් පැය 24ක් දක්වා රැඳී ඉන්නවා. Log එක `.local-check/desktop-update.log` තුළ බලන්න.

PC එකේම build කරන්නත් පුළුවන්.

1. Project එක වෙනස් කළාට පස්සේ එහි `.venv` එක තවම නැත්නම් **Start-ACS-Studio.cmd** එක පාරක් run කරන්න. Build කරන PC එකේ FFmpeg සහ ffprobe තිබිය යුතුයි.
2. **Build-Standalone.cmd** run කරන්න. අවශ්‍ය Python packages install කරලා PyInstaller එකෙන් `dist\ACS Subtitle Studio.exe` හදනවා. Automatic Updates සක්‍රිය වෙන්නේ GitHub Actions හරහා version අංකය ඇතුළත් කරලා නිකුත් කළ builds වලයි. ඒ නිසා local development builds වෙනස් වෙන්නේ නැහැ.
3. Setup එකත් අවශ්‍ය නම් `rtk proxy .\.venv\Scripts\python.exe -B tools\build_installer.py` run කරන්න. මේ script එක [Inno Setup 6.7.4](https://github.com/jrsoftware/issrc/releases/tag/is-6_7_4) download කර SHA-256 අගය තහවුරු කරලා තාවකාලිකව භාවිතා කරනවා. ප්‍රතිඵලය `dist\ACS-Subtitle-Studio-Setup.exe` තුළ තියෙනවා.

## Local models

- Speech recognition uses SYSTRAN Faster Whisper with a multilingual Whisper model and Silero speech detection. [Faster Whisper](https://github.com/SYSTRAN/faster-whisper)
- English-to-Sinhala translation uses HPLT's HPLT+OPUS Marian model (CC BY 4.0), converted to CTranslate2 INT8 on first use. [HPLT English-to-Sinhala checkpoint](https://huggingface.co/HPLT/translate-en-si-v2.0-hplt_opus)
- Multilingual translation uses Meta M2M100 418M with an INT8 conversion for CTranslate2. [M2M100](https://huggingface.co/facebook/m2m100_418M) · [INT8 checkpoint](https://huggingface.co/mydubber-org/m2m100-418M-ct2-int8)
- Detailed translation uses Google's MADLAD-400 3B MT with a CTranslate2 INT8 conversion (Apache 2.0). [MADLAD-400](https://huggingface.co/google/madlad400-3b-mt) · [INT8 checkpoint](https://huggingface.co/Zoowr/madlad400-3b-mt-ct2-int8)
- Dialogue comparison uses multilingual E5 Small through ONNX Runtime. [E5 Small](https://huggingface.co/intfloat/multilingual-e5-small) · [ONNX checkpoint](https://huggingface.co/Xenova/multilingual-e5-small)
