from flask import Flask, render_template, request, jsonify, send_file
import yt_dlp
import os
import uuid

app = Flask(__name__)
DOWNLOAD_DIR = os.path.join(os.getcwd(), "downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)


def clean_formats(formats):
    """
    Return:
      - video entries: format_id set to "<itag>+bestaudio/best" so yt-dlp
        downloads video(itag) and merges best audio automatically.
      - single best audio entry: chosen by highest abr (audio-only).
    Only MP4 video entries are included; webm ignored.
    """
    results = []
    seen_heights = set()

    # collect video mp4 qualities
    for f in formats:
        if f.get("ext") == "mp4" and f.get("vcodec") != "none":
            height = f.get("height")
            if height and height not in seen_heights:
                # create selector that ensures audio will be merged
                selector = f"{f['format_id']}+bestaudio/best"
                results.append({
                    "format_id": selector,
                    "label": f"{height}p",
                    "type": "video"
                })
                seen_heights.add(height)

    # pick best audio (audio-only formats: vcodec == 'none')
    best_audio = None
    for f in formats:
        if f.get("vcodec") == "none" and f.get("acodec") != "none":
            abr = f.get("abr") or 0
            if not best_audio or abr > (best_audio.get("abr") or 0):
                best_audio = f

    if best_audio:
        # use format_id of best audio (yt-dlp will convert to mp3 on download)
        results.append({
            "format_id": best_audio["format_id"],
            "label": f"Best Audio (mp3 {best_audio.get('abr','?')} kbps)",
            "type": "audio"
        })

    return results


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/formats", methods=["POST"])
def formats():
    data = request.get_json() or {}
    url = data.get("url", "")
    if not url:
        return jsonify({"error": "No URL provided."}), 400

    # this main mode is YouTube-only
    if ("youtube.com" not in url) and ("youtu.be" not in url):
        return jsonify({"error": "This mode supports YouTube only. Use Other Platforms tab."}), 400

    ydl_opts = {"quiet": True, "skip_download": True}
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            formats_list = clean_formats(info.get("formats", []))
            title = info.get("title", "video")
            return jsonify({"formats": formats_list, "title": title})
    except Exception as e:
        return jsonify({"error": "Failed to extract info: " + str(e)}), 500


@app.route("/download", methods=["POST"])
def download():
    data = request.get_json() or {}
    url = data.get("url")
    format_id = data.get("format_id")   # may be selector like "<itag>+bestaudio/best"
    title = data.get("title", "video")
    dl_type = data.get("type", "video")  # "video" or "audio"

    if not url or not format_id:
        return jsonify({"error": "Missing parameters"}), 400

    # safe base template (yt-dlp will expand %(ext)s)
    safe_title = "".join(c if c.isalnum() or c in " _-" else "_" for c in title)[:80]
    outtmpl = os.path.join(DOWNLOAD_DIR, f"{safe_title}_{uuid.uuid4().hex[:6]}.%(ext)s")

    ydl_opts = {
        "format": format_id,
        "outtmpl": outtmpl,
        "quiet": True,
    }

    # If audio requested, add postprocessor to convert to mp3 (320 kbps)
    if dl_type == "audio":
        ydl_opts["postprocessors"] = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "320",
        }]

    # For video ensure merged output is mp4 if possible (helps merging)
    if dl_type == "video":
        ydl_opts["merge_output_format"] = "mp4"

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])

        # find most recent file in DOWNLOAD_DIR (the downloaded output)
        files = [os.path.join(DOWNLOAD_DIR, f) for f in os.listdir(DOWNLOAD_DIR)]
        final_file = max(files, key=os.path.getctime)

        # ensure file exists and return it
        return send_file(final_file, as_attachment=True)
    except Exception as e:
        return jsonify({"error": "Download failed: " + str(e)}), 500


# ---------- Other platforms (unchanged) ----------
@app.route("/other_download", methods=["POST"])
def other_download():
    data = request.get_json() or {}
    url = data.get("url")
    if not url:
        return jsonify({"error": "No URL provided"}), 400

    uid = str(uuid.uuid4())[:8]
    filename = os.path.join(DOWNLOAD_DIR, f"download_{uid}.%(ext)s")
    ydl_opts = {"outtmpl": filename, "quiet": True}

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        files = [os.path.join(DOWNLOAD_DIR, f) for f in os.listdir(DOWNLOAD_DIR)]
        final_file = max(files, key=os.path.getctime)
        return send_file(final_file, as_attachment=True)
    except Exception as e:
        return jsonify({"error": "Download failed: " + str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True)
