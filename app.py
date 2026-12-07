import os, uuid, subprocess, re, json
from pathlib import Path
from flask import Flask, request, jsonify, send_from_directory
from werkzeug.utils import secure_filename

ROOT=Path(__file__).parent
UPLOAD=ROOT/"uploads"; OUT=ROOT/"outputs"
UPLOAD.mkdir(exist_ok=True); OUT.mkdir(exist_ok=True)
app=Flask(__name__, static_folder="static")
app.config["MAX_CONTENT_LENGTH"]=1024*1024*1024
WHISPER_MODEL=None

def run(cmd):
    p=subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout)[-2200:])
    return p.stdout

def duration(path):
    out=run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path)])
    return float(out.strip())

def get_transcript(path):
    global WHISPER_MODEL
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise RuntimeError("Subtitle otomatis membutuhkan faster-whisper. Jalankan: pip install -r requirements.txt")
    if WHISPER_MODEL is None:
        model_name=os.getenv("CLIPZ_WHISPER_MODEL","base")
        device=os.getenv("CLIPZ_DEVICE","cpu")
        compute=os.getenv("CLIPZ_COMPUTE_TYPE","int8" if device=="cpu" else "float16")
        WHISPER_MODEL=WhisperModel(model_name,device=device,compute_type=compute)
    segments, info=WHISPER_MODEL.transcribe(str(path),beam_size=5,vad_filter=True,word_timestamps=False)
    rows=[]
    for s in segments:
        text=(s.text or "").strip()
        if text: rows.append({"start":float(s.start),"end":float(s.end),"text":text})
    return rows, getattr(info,"language","unknown")

def srt_time(sec):
    ms=max(0,int(round(sec*1000)))
    h,ms=divmod(ms,3600000); m,ms=divmod(ms,60000); s,ms=divmod(ms,1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def write_srt(rows,path,offset=0,limit=None):
    out=[]; n=1
    for r in rows:
        a=max(0,r["start"]-offset); b=max(0,r["end"]-offset)
        if limit is not None:
            if b<=0 or a>=limit: continue
            a=max(0,a); b=min(limit,b)
        if b<=a: continue
        out += [str(n),f"{srt_time(a)} --> {srt_time(b)}",r["text"],""]
        n+=1
    Path(path).write_text("\n".join(out),encoding="utf-8")

def score_window(rows,start,end):
    words=[]
    text=[]
    duration=max(1,end-start)
    for r in rows:
        if r["end"]>start and r["start"]<end:
            text.append(r["text"])
            words.extend(re.findall(r"[\w']+",r["text"].lower()))
    joined=" ".join(text)
    if not words: return 0
    hooks=["rahasia","ternyata","kenapa","bagaimana","cara","jangan","ingat","penting","uang","profit",
           "rugi","berhasil","gagal","terbukti","fakta","masalah","solusi","kaget","bayangkan","akhirnya",
           "kesalahan","tips","trik","wow","serius","percaya","hasilnya","mudah"]
    hook_count=sum(1 for w in words if w in hooks)
    punctuation=sum(joined.count(p) for p in ["!","?"])
    density=len(words)/duration
    # Ranking heuristic from transcript features; not a prediction of virality.
    return density*1.2 + hook_count*1.8 + punctuation*1.3 + min(len(words),120)*0.015

def choose_highlights(rows,total,target,max_clips=5):
    if not rows: return [(0,min(total,target),0)]
    if total<=target: return [(0,total,score_window(rows,0,total))]
    step=max(5,target/5)
    candidates=[]
    pos=0.0
    while pos+target<=total+0.01:
        candidates.append((pos,min(total,pos+target),score_window(rows,pos,min(total,pos+target))))
        pos+=step
    if not candidates:
        candidates=[(0,total,score_window(rows,0,total))]
    chosen=[]
    for c in sorted(candidates,key=lambda x:x[2],reverse=True):
        if all(c[1]<=x[0] or c[0]>=x[1] for x in chosen):
            chosen.append(c)
        if len(chosen)>=max_clips: break
    return sorted(chosen,key=lambda x:x[0])

@app.get("/")
def home(): return send_from_directory("static","index.html")

@app.post("/api/clip")
def clip():
    job=uuid.uuid4().hex[:10]
    src=UPLOAD/(job+"_source.mp4")
    mode=request.form.get("mode","auto")
    seconds=max(10,min(90,int(request.form.get("seconds",60))))
    start=max(0,float(request.form.get("start",0) or 0))
    end=float(request.form.get("end",0) or 0)
    url=request.form.get("url","").strip()
    subtitles=request.form.get("subtitles","true").lower()=="true"
    try:
        if "video" in request.files and request.files["video"].filename:
            request.files["video"].save(src)
        elif url.startswith(("https://","http://")):
            run(["yt-dlp","--no-playlist","-f","bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b","--merge-output-format","mp4","-o",str(src),url])
            if not src.exists():
                candidates=list(UPLOAD.glob(job+"_source.*"))
                if candidates: src=candidates[0]
        else:
            return jsonify(error="Upload video atau masukkan URL video langsung."),400

        total=duration(src)
        transcript=[]; language="belum dianalisis"
        if subtitles or mode=="auto":
            transcript,language=get_transcript(src)

        if mode=="manual":
            if end<=start: return jsonify(error="Waktu akhir harus lebih besar dari waktu awal."),400
            segments=[(start,min(end,total),0)]
        else:
            segments=choose_highlights(transcript,total,seconds,5)

        results=[]
        for i,(a,b,score) in enumerate(segments,1):
            target=OUT/f"{job}_clip_{i}.mp4"
            cmd=["ffmpeg","-y","-ss",str(a),"-i",str(src),"-t",str(max(1,b-a)),
                 "-vf","scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"]
            srt_file=OUT/f"{job}_clip_{i}.srt"
            if subtitles:
                write_srt(transcript,srt_file,a,b-a)
                # Burn readable captions into the exported vertical clip.
                escaped=str(srt_file.resolve()).replace("\\","/").replace(":","\\:").replace("'","\\'")
                cmd[-1]+=f",subtitles='{escaped}':force_style='FontName=Arial,FontSize=18,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=1,Alignment=2,MarginV=90'"
            cmd += ["-c:v","libx264","-preset","veryfast","-crf","23","-c:a","aac","-b:a","128k","-movflags","+faststart",str(target)]
            run(cmd)
            results.append({"name":target.name,"url":f"/outputs/{target.name}",
                "subtitle_url":f"/outputs/{srt_file.name}" if subtitles else None,
                "start":round(a,1),"end":round(b,1),"score":round(score,2)})
        return jsonify(clips=results,message="Clip selesai dibuat.",language=language,
                       subtitle_enabled=subtitles,
                       note="Skor momen adalah ranking heuristik dari transkrip, bukan prediksi viral.")
    except Exception as e:
        return jsonify(error=f"Gagal memproses video: {e}"),500
    finally:
        if src.exists(): src.unlink(missing_ok=True)

@app.get("/outputs/<path:name>")
def output(name): return send_from_directory(OUT,name,as_attachment=True)

if __name__=="__main__":
    app.run(host="0.0.0.0",port=5000,debug=False)
