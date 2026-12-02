"""Independent checks of the paper's rays: conserved E, L_z and g u u = 0, against the metric evaluated here.

    python check.py <spin> [results dir]   (run in this directory, after ../run.sh geodesic.lyx <results dir>)
"""
import numpy as np, sys
a=float(sys.argv[1]); M=1.0; h=0.1; d=sys.argv[2] if len(sys.argv)>2 else "."  # d: the results (records) directory
X=np.loadtxt(f"{d}/path.csv",delimiter=",",comments="#").reshape(-1,37,4); U=np.loadtxt(f"{d}/speed.csv",delimiter=",",comments="#").reshape(-1,37,4)
x,y,z=X[...,1],X[...,2],X[...,3]; R2=x*x+y*y+z*z-a*a; r=np.sqrt((R2+np.sqrt(R2**2+4*a*a*z*z))/2)
l=np.stack([1+0*r,(r*x+a*y)/(r*r+a*a),(r*y-a*x)/(r*r+a*a),z/r],-1); H=M*r**3/(r**4+a*a*z*z)
eta=np.diag([-1.,1,1,1]); lu=(l*U).sum(-1); low=U@eta+2*(H*lu)[...,None]*l
E=-low[...,0]; L=x*low[...,2]-y*low[...,1]; N=(low*U).sum(-1)
rmin=np.where(np.isfinite(r),r,0).min(0); rh=1+np.sqrt(1-a*a); esc=(np.nan_to_num(r,nan=0)>1.02*rh).all(0)&(np.nan_to_num(r[-1])>5)
b=np.loadtxt("start_x.csv",delimiter=",")[:,2]; imp=L[0]/E[0]
for nm,q in (("E",E),("Lz",L),("norm",N)): print(nm,"drift of escaping rays:",np.nanmax(np.abs(q-q[0])[:,esc]/(np.abs(E[0]) if nm=="norm" else np.maximum(1,np.abs(q[0])))[esc] if nm!="norm" else np.abs(q[:,esc])))
print("escaped",esc.sum(),"captured impact parameters:",imp[~esc].min().round(2),imp[~esc].max().round(2),"; nearest escaping:",imp[esc][imp[esc]<0].max().round(3),imp[esc][imp[esc]>0].min().round(3))
