import io
import os
import shutil
import threading
import warnings
import subprocess
import tempfile
import importlib.util
import time
from tkinter import (
    Tk,
    Label,
    Text,
    Button,
    StringVar,
    BooleanVar,
    OptionMenu,
    END,
    Checkbutton,
    filedialog,
    messagebox,
)

from gtts import gTTS
from langdetect import detect, DetectorFactory
import imageio_ffmpeg
from pydub.playback import play
try:
    import simpleaudio as sa  # 비동기 재생용 (루프 지원)
except Exception:
    sa = None  # simpleaudio 미설치 시 pydub.playback 사용

# ==== ffmpeg 설정 및 pydub 경고 숨기기 ====

# pydub에서 나오는 RuntimeWarning(ffmpeg 못 찾겠다는 경고)을 숨긴다.
warnings.filterwarnings("ignore", category=RuntimeWarning, module="pydub.utils")

# imageio-ffmpeg가 설치한 ffmpeg 실행 파일 경로 얻기
ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
ffmpeg_dir = os.path.dirname(ffmpeg_exe)

# PATH에 ffmpeg 폴더를 추가해서 pydub이 ffmpeg를 찾을 수 있도록 한다.
os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")

from pydub import AudioSegment  # ⚠️ 반드시 위 설정 이후에 import 해야 함

# pydub이 사용할 ffmpeg, ffprobe 실행 파일을 직접 지정한다.
AudioSegment.converter = ffmpeg_exe
ffprobe_exe = shutil.which("ffprobe") or os.path.join(ffmpeg_dir, "ffprobe.exe")
AudioSegment.ffprobe = ffprobe_exe if (ffprobe_exe and os.path.exists(ffprobe_exe)) else None
ffplay_exe = shutil.which("ffplay") or os.path.join(ffmpeg_dir, "ffplay.exe")
ffplay_exe = ffplay_exe if (ffplay_exe and os.path.exists(ffplay_exe)) else None

# langdetect 결과를 항상 동일하게 만들기 위한 seed 고정
DetectorFactory.seed = 0

# ===== 기본 설정 (밀리초 단위) =====
LONG_SILENCE_MS = 1500   # 문장 블록 사이 정적 (1.5초)
SHORT_SILENCE_MS = 800   # 영어 반복 사이 정적 (0.8초)
DEFAULT_OUTPUT = "practice_auto_lang.mp3"
VOICE_TLD_OPTIONS = [
    ("Default (US)", "com"),
    ("UK", "co.uk"),
    ("Australia", "com.au"),
    ("India", "co.in"),
    ("Canada", "ca"),
    ("Korea", "co.kr"),
]
def detect_lang_for_tts(text: str) -> str:
    """
    langdetect로 언어를 감지하고 gTTS용 언어 코드로 매핑한다.
    지원: ko, en, sv, no (nb, nn 포함)
    감지 실패 또는 미지원 언어는 기본적으로 'en'으로 처리한다.
    """
    try:
        code = detect(text)
    except Exception:
        return "en"

    # gTTS에서 그대로 쓸 수 있는 코드
    if code in ("ko", "en", "sv", "no"):
        return code

    # 노르웨이어(보크몰/니노르스크)에 해당하는 코드들을 no로 통일
    if code in ("nb", "nn"):
        return "no"

    # 그 외에는 영어로 처리
    return "en"


def create_audio_segment(text: str, tts_lang: str, tld: str = "com") -> AudioSegment:
    """
    주어진 텍스트와 언어 코드로 gTTS 음성을 생성하고 AudioSegment로 반환한다.
    """
    tts = gTTS(text=text, lang=tts_lang, tld=tld)
    fp = io.BytesIO()
    tts.write_to_fp(fp)
    fp.seek(0)
    return AudioSegment.from_file(fp, format="mp3")


def build_audio_from_lines(lines, tld: str = "com"):
    """
    여러 줄의 텍스트로부터 하나의 AudioSegment를 생성한다.
    - 각 줄은 하나의 문장 블록으로 간주한다.
    - 언어를 자동 감지한 뒤 해당 언어로 TTS를 생성한다.
    - 영어(en)는 연습용으로 3번 반복하고, 나머지 언어는 1번만 읽는다.
    - 문장 블록 사이에는 LONG_SILENCE_MS 만큼 정적을 삽입한다.
    """
    final_audio = AudioSegment.silent(duration=0)
    silence_long = AudioSegment.silent(duration=LONG_SILENCE_MS)
    silence_short = AudioSegment.silent(duration=SHORT_SILENCE_MS)

    first_block = True
    detected_info = []  # (줄 번호, 텍스트, 언어 코드)를 저장하여 나중에 요약 표시

    for idx, raw in enumerate(lines, start=1):
        text = raw.strip()
        if not text:
            continue

        lang_code = detect_lang_for_tts(text)
        detected_info.append((idx, text, lang_code))

        if not first_block:
            final_audio += silence_long

        # 한국어 이외는 3번 반복해서 연습용으로 사용
        seg = create_audio_segment(text, lang_code, tld=tld)
        if lang_code == "ko":
            final_audio += seg
        else:
            final_audio += seg + silence_short + seg + silence_short + seg

        first_block = False

    return final_audio, detected_info


class AutoLangTTSApp:
    def __init__(self, root: Tk):
        # 메인 윈도우 제목 설정
        self.root = root
        root.title("Auto Language Detection TTS Generator")
        self.last_audio_segment = None  # 최근 생성된 오디오를 재생할 때 사용
        self.last_output_path = DEFAULT_OUTPUT
        self.loop_playback = BooleanVar(value=False)
        self.stop_play_event = threading.Event()
        self.voice_tld = StringVar(value="com")
        self.play_obj = None  # simpleaudio playback object
        self.play_thread = None
        self.ffplay_proc = None

        # 안내 라벨 (영어 문구 사용)
        Label(
            root,
            text=(
                "Enter one sentence per line.\n"
                "Example:\n"
                "  거기에 갔더니 벌써 문을 닫았지 뭐야.\n"
                "  When I got there, it was already closed.\n"
                "  När jag kom dit var det redan stängt.\n"
                "  Da jeg kom dit, var det allerede stengt.\n"
            )
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=5, pady=5)

        # 여러 줄 텍스트 입력 위젯
        self.text_input = Text(root, width=80, height=10)
        self.text_input.grid(row=1, column=0, columnspan=2, padx=5, pady=5)

        # 출력 파일명 라벨
        Label(root, text="Output file name").grid(
            row=2, column=0, sticky="w", padx=5, pady=5
        )

        # 출력 파일명을 표시·편집할 Text 위젯
        self.output_var = StringVar(value=DEFAULT_OUTPUT)
        self.entry_output = Text(root, height=1, width=50)
        self.entry_output.insert("1.0", DEFAULT_OUTPUT)
        self.entry_output.grid(row=2, column=0, sticky="e", padx=120, pady=5)

        # 파일 저장 경로 선택 버튼
        self.btn_browse = Button(root, text="Browse...", command=self.browse_output)
        self.btn_browse.grid(row=2, column=1, sticky="e", padx=5, pady=5)

        # 음성/억양 선택 (gTTS tld)
        Label(root, text="Voice/Accent (gTTS)").grid(row=3, column=0, sticky="w", padx=5, pady=5)
        self.voice_option = OptionMenu(
            root,
            self.voice_tld,
            *[val for _, val in VOICE_TLD_OPTIONS],
        )
        self.voice_option.grid(row=3, column=0, sticky="e", padx=120, pady=5)

        # 상태 표시용 라벨
        self.status_var = StringVar(value="Ready")
        self.label_status = Label(root, textvariable=self.status_var, fg="blue")
        self.label_status.grid(row=4, column=0, columnspan=2, sticky="w", padx=5, pady=5)

        # 음성 파일 생성 버튼
        self.btn_generate = Button(root, text="Generate Audio", command=self.on_generate_clicked)
        self.btn_generate.grid(row=5, column=0, pady=10, padx=5, sticky="e")

        # 재생 버튼
        self.btn_play = Button(root, text="Play Audio", command=self.on_play_clicked)
        self.btn_play.grid(row=5, column=1, pady=10, padx=5, sticky="w")

        # 루프 체크박스
        self.chk_loop = Checkbutton(root, text="Loop playback", variable=self.loop_playback)
        self.chk_loop.grid(row=6, column=0, sticky="w", padx=5, pady=5)

        # 정지 버튼
        self.btn_stop = Button(root, text="Stop", command=self.on_stop_clicked, state="disabled")
        self.btn_stop.grid(row=6, column=1, sticky="w", padx=5, pady=5)

    def browse_output(self):
        """
        출력 MP3 파일을 저장할 경로를 파일 대화상자로 선택한다.
        """
        filename = filedialog.asksaveasfilename(
            defaultextension=".mp3",
            filetypes=[("MP3 files", "*.mp3"), ("All files", "*.*")]
        )
        if filename:
            self.output_var.set(filename)
            self.entry_output.delete("1.0", END)
            self.entry_output.insert("1.0", filename)

    def on_generate_clicked(self):
        """
        'Generate Audio' 버튼이 눌렸을 때 실행되는 콜백.
        입력 텍스트를 읽어와서 쓰레드에서 음성을 생성한다.
        """
        raw_text = self.text_input.get("1.0", END)
        lines = raw_text.splitlines()

        # 유효한 줄이 하나도 없으면 경고
        if not any(line.strip() for line in lines):
            messagebox.showwarning("Input required", "Please enter at least one sentence.")
            return

        # 출력 파일 경로 결정
        output_path = self.entry_output.get("1.0", END).strip() or self.output_var.get().strip()
        if not output_path:
            output_path = DEFAULT_OUTPUT
        self.last_output_path = output_path

        # 버튼 비활성화 및 상태 메시지 변경
        self.btn_generate.config(state="disabled")
        self.status_var.set("Generating audio... Please wait.")

        # GUI 멈춤을 방지하기 위해 별도 쓰레드에서 처리
        threading.Thread(
            target=self.generate_audio_thread,
            args=(lines, output_path, self.voice_tld.get()),
            daemon=True,
        ).start()

    def generate_audio_thread(self, lines, output_path, voice_tld):
        """
        실제 음성 파일 생성을 수행하는 쓰레드용 함수.
        예외 처리와 완료 후 메시지 표시까지 담당한다.
        """
        final_audio = None
        try:
            if not AudioSegment.ffprobe or not os.path.exists(AudioSegment.ffprobe):
                self.status_var.set("ffprobe not found.")
                messagebox.showerror(
                    "Error",
                    "ffprobe not found. Install ffmpeg (includes ffprobe) or put ffprobe.exe in PATH."
                )
                return

            final_audio, detected_info = build_audio_from_lines(lines, tld=voice_tld)

            # 최종 오디오 길이가 0이면 유효한 문장이 없다고 간주
            if len(final_audio) == 0:
                self.status_var.set("No valid sentences.")
                messagebox.showwarning("Warning", "No valid sentences found.")
                return

            # 출력 디렉터리가 없으면 생성
            out_dir = os.path.dirname(output_path)
            if out_dir and not os.path.exists(out_dir):
                os.makedirs(out_dir, exist_ok=True)

            # MP3로 내보내기
            final_audio.export(output_path, format="mp3")

            # 언어 감지 결과 요약 문자열 생성
            info_lines = []
            for idx, text, lang_code in detected_info:
                info_lines.append(f"Line {idx}: [{lang_code}] {text}")
            info_msg = "\n".join(info_lines)

            self.status_var.set(f"Done! File saved: {output_path}")
            messagebox.showinfo(
                "Done",
                f"Audio file has been generated.\n\n"
                f"Saved to:\n{output_path}\n\n"
                f"Voice/Accent (tld): {voice_tld}\n\n"
                f"Language detection result:\n{info_msg}"
            )
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.status_var.set("Error")
            messagebox.showerror(
                "Error",
                "An error occurred:\n{}\n\n"
                "Please check gTTS, pydub, langdetect, imageio-ffmpeg\n"
                "and your internet connection.".format(e)
            )
        finally:
            # 작업이 끝나면 버튼을 다시 활성화
            self.btn_generate.config(state="normal")
            if final_audio is not None:
                self.last_audio_segment = final_audio

    def _resolve_output_path(self):
        """
        Text 위젯/기존 기록을 바탕으로 재생할 MP3 경로를 결정한다.
        """
        path = self.entry_output.get("1.0", END).strip() or self.output_var.get().strip()
        return path or self.last_output_path or DEFAULT_OUTPUT

    def on_play_clicked(self):
        """
        'Play Audio' 버튼 콜백. 생성된 오디오를 바로 재생한다.
        """
        if getattr(self, "play_thread", None) and self.play_thread.is_alive():
            messagebox.showinfo("Playing", "Audio is already playing.")
            return
        if self.play_obj and self._is_playing():
            messagebox.showinfo("Playing", "Audio is already playing.")
            return

        # 현재 메모리에 있는 AudioSegment가 있으면 우선 사용
        segment = self.last_audio_segment
        output_path = self._resolve_output_path()

        # 메모리에 없으면 파일에서 로드
        if segment is None:
            if not os.path.exists(output_path):
                messagebox.showwarning(
                    "Audio not found",
                    "No generated audio in memory and the file was not found.\n"
                    "Please generate audio first or choose an existing MP3 file."
                )
                return
            try:
                segment = AudioSegment.from_file(output_path)
            except Exception as e:
                messagebox.showerror("Playback error", f"Failed to load audio file.\n\n{e}")
                return
            self.last_audio_segment = segment

        # ffplay를 사용할 때 필요할 수 있으므로 파일이 없는 경우 임시로 저장
        if not os.path.exists(output_path):
            try:
                # mp3로 임시 저장
                tmp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
                tmp_file.close()
                segment.export(tmp_file.name, format="mp3")
                output_path = tmp_file.name
            except Exception as e:
                messagebox.showerror("Playback error", f"Failed to prepare audio file.\n\n{e}")
                return

        self.btn_play.config(state="disabled")
        self.btn_stop.config(state="normal")
        loop_enabled = bool(self.loop_playback.get())
        self.status_var.set("Playing audio..." + (" (loop)" if loop_enabled else ""))
        self.stop_play_event.clear()

        # ffplay가 있으면 ffplay 기반 루프 재생 (simpleaudio 대신)
        if ffplay_exe:
            self.play_thread = threading.Thread(
                target=self.play_audio_thread_ffplay,
                args=(output_path, loop_enabled),
                daemon=True,
            )
        elif sa:
            self.play_thread = threading.Thread(
                target=self.play_audio_thread_simpleaudio,
                args=(segment, loop_enabled),
                daemon=True,
            )
        else:
            # simpleaudio가 없을 때 기존 쓰레드+blocking 재생
            self.play_thread = threading.Thread(
                target=self.play_audio_thread,
                args=(segment, loop_enabled),
                daemon=True,
            )
        self.play_thread.start()

    def play_audio_thread(self, segment: AudioSegment, loop_enabled: bool):
        """
        별도 쓰레드에서 오디오를 재생한다.
        """
        try:
            while not self.stop_play_event.is_set():
                play(segment)
                if not loop_enabled:
                    break
            if self.stop_play_event.is_set():
                self.status_var.set("Playback stopped.")
            else:
                self.status_var.set("Playback finished.")
        except Exception as e:
            self.status_var.set("Playback failed.")
            needs_simpleaudio = not bool(importlib.util.find_spec("simpleaudio"))
            extra = (
                "\nInstall simpleaudio or add ffplay (comes with ffmpeg) to PATH."
                if needs_simpleaudio else ""
            )
            messagebox.showerror("Playback failed", f"Could not play audio.\n\n{e}{extra}")
        finally:
            self.btn_play.config(state="normal")
            self.btn_stop.config(state="disabled")

    def on_stop_clicked(self):
        """
        재생 중단 버튼 콜백.
        """
        self.stop_play_event.set()
        self.status_var.set("Stopping playback...")
        if self.play_obj:
            try:
                self.play_obj.stop()
            except Exception:
                pass
            self.play_obj = None
        # 재생 스레드가 정리될 시간을 약간 준다.
        if getattr(self, "play_thread", None) and self.play_thread.is_alive():
            self.root.after(100, lambda: None)

    # === simpleaudio 기반 비동기 루프 재생 ===
    def _segment_to_wave_obj(self, segment: AudioSegment):
        """
        AudioSegment를 simpleaudio WaveObject로 변환한다.
        """
        return sa.WaveObject(
            segment.raw_data,
            num_channels=segment.channels,
            bytes_per_sample=segment.sample_width,
            sample_rate=segment.frame_rate,
        )

    def _play_with_simpleaudio(self, segment: AudioSegment, loop_enabled: bool):
        """
        이전 버전 호환: 호출되지 않지만 남겨둔 스텁.
        """
        self.play_audio_thread_simpleaudio(segment, loop_enabled)

    def _is_playing(self):
        try:
            return self.play_obj and self.play_obj.is_playing()
        except Exception:
            return False

    def play_audio_thread_simpleaudio(self, segment: AudioSegment, loop_enabled: bool):
        """
        simpleaudio를 사용해 별도 쓰레드에서 재생/루프를 관리한다.
        """
        try:
            pcm_data = segment.raw_data
            channels = segment.channels
            sample_width = segment.sample_width
            frame_rate = segment.frame_rate
            while not self.stop_play_event.is_set():
                self.play_obj = sa.play_buffer(pcm_data, channels, sample_width, frame_rate)
                # 재생 중 모니터링 및 정지 처리
                while True:
                    if self.stop_play_event.is_set():
                        self.play_obj.stop()
                        break
                    if not self._is_playing():
                        break
                    time.sleep(0.1)
                if not loop_enabled or self.stop_play_event.is_set():
                    break
            if self.stop_play_event.is_set():
                self.status_var.set("Playback stopped.")
            else:
                self.status_var.set("Playback finished.")
        except Exception as e:
            self.status_var.set("Playback failed.")
            messagebox.showerror("Playback failed", f"Could not play audio.\n\n{e}")
        finally:
            try:
                if self.play_obj:
                    self.play_obj.stop()
            except Exception:
                pass
            self.play_obj = None
            self.btn_play.config(state="normal")
            self.btn_stop.config(state="disabled")

    def play_audio_thread_ffplay(self, file_path: str, loop_enabled: bool):
        """
        ffplay(FFmpeg) 프로세스로 재생/루프를 관리한다. simpleaudio가 불안정할 때 사용.
        """
        try:
            while not self.stop_play_event.is_set():
                cmd = [
                    ffplay_exe,
                    "-nodisp",
                    "-autoexit",
                    "-loglevel",
                    "quiet",
                    file_path,
                ]
                self.ffplay_proc = subprocess.Popen(cmd)
                # 프로세스 완료 대기
                while self.ffplay_proc.poll() is None and not self.stop_play_event.is_set():
                    time.sleep(0.1)

                # 정지 요청 시 프로세스 종료
                if self.stop_play_event.is_set():
                    self.ffplay_proc.terminate()
                    break

                if not loop_enabled:
                    break

            if self.stop_play_event.is_set():
                self.status_var.set("Playback stopped.")
            else:
                self.status_var.set("Playback finished.")
        except Exception as e:
            self.status_var.set("Playback failed.")
            messagebox.showerror("Playback failed", f"Could not play via ffplay.\n\n{e}")
        finally:
            if self.ffplay_proc and self.ffplay_proc.poll() is None:
                try:
                    self.ffplay_proc.terminate()
                except Exception:
                    pass
            self.ffplay_proc = None
            self.btn_play.config(state="normal")
            self.btn_stop.config(state="disabled")

if __name__ == "__main__":
    # Tkinter 메인 루프 시작
    root = Tk()
    app = AutoLangTTSApp(root)
    root.mainloop()
