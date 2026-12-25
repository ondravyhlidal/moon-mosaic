import tkinter as tk
BG, PANEL, LINE = '#10141b', '#1b222e', '#303c4d'
WHITE, MUTED, BLUE = '#edf2fa', '#a8b7cc', '#81d8ec'


def label(parent,text,color=WHITE,size=10,bold=False,**options):
    return tk.Label(parent,text=text,bg=parent['bg'],fg=color,
                    font=('Segoe UI',size,'bold' if bold else 'normal'),**options)


def button(parent,text,command,primary=False):
    return tk.Button(parent,text=text,command=command,relief='flat',bd=0,
                     cursor='hand2',padx=12,pady=7,font=('Segoe UI',10,'bold'),
                     bg=BLUE if primary else LINE,fg=BG if primary else WHITE,
                     disabledforeground='#607489',activebackground='#b1e6f4',
                     activeforeground=BG)


