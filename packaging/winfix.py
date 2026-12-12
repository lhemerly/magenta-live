from pathlib import Path
p=Path('engine/app/cli/main.cpp')
s=p.read_text()
s='#include <io.h>\n#include <fcntl.h>\nstatic int pcm_fd=-1;\n'+s
s=s.replace('int wmain(int argc, wchar_t ** wargv) {','''int wmain(int argc, wchar_t ** wargv) {
    if (std::getenv("MRT3_STREAM_PCM_ONLY")) {
        _setmode(_fileno(stdin), _O_BINARY);
        pcm_fd = _dup(_fileno(stdout));
        if (pcm_fd<0 || _setmode(pcm_fd,_O_BINARY)<0 || _dup2(_fileno(stderr),_fileno(stdout))!=0) return 2;
    }''')
s=s.replace('!live_pcm.is_open() ||','pcm_fd<0 ||').replace('live_pcm.is_open() &&','pcm_fd>=0 &&')
i=s.index('                    live_pcm.write(')
j=s.index('                        throw',i)
s=s[:i]+'''                    auto size = audio.samples.size()*sizeof(float);
                    if (_write(pcm_fd,audio.samples.data(),static_cast<unsigned>(size)) != static_cast<int>(size)) {
'''+s[j:]
p.write_text(s)
