"""Run the native dialog on the main thread of a short-lived child process."""

import sys


def main(mode: str) -> None:
	import tkinter as tk
	from tkinter import filedialog

	root = tk.Tk()
	try:
		root.withdraw()
		root.attributes("-topmost", True)
		if mode == "file":
			path = filedialog.askopenfilename(parent=root, title="Select Audio File")
		else:
			path = filedialog.askdirectory(parent=root, title="Select Music Library Folder")
		# A Windows pipe can otherwise silently encode paths in the system code page.
		sys.stdout.buffer.write((path or "").encode("utf-8"))
	finally:
		root.destroy()


if __name__ == "__main__":
	main(sys.argv[1])
