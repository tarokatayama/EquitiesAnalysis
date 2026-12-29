from .app import create_app

if __name__ == "__main__":
    print("Open http://127.0.0.1:5000 in your browser. Press Ctrl+C to stop.")
    create_app().run(host="127.0.0.1", port=5000, threaded=True)
