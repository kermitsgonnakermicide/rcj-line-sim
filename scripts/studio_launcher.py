import sys

import customtkinter as ctk

from line_sim.studio import Studio, main

if __name__ == '__main__':
    if sys.argv[1:] == ['--smoke-test']:
        root = ctk.CTk()
        studio = Studio(root)
        root.after(500, studio.close)
        root.mainloop()
    else:
        main()
