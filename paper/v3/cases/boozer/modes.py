"""Largest modes of B, nu and Lambda on three surfaces: python modes.py <results dir of boozer.lyx>"""
import sys
import numpy as np
m=np.loadtxt("m.csv");n=np.loadtxt("n.csv")
for f in("Bc","nu","Lambda"):
    a=np.loadtxt(f"{sys.argv[1]}/{f}.csv",delimiter=",",comments="#").reshape(9,-1)
    for s in(0,4,8):
        i=np.argsort(-np.abs(a[s]))[:7];print(f,s,[(int(m[j]),int(n[j]),float(round(a[s,j]/(a[s,i[0]] if f=="Bc" else 1),5))) for j in i])
