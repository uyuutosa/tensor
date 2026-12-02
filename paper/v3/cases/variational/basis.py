import numpy as np
from scipy.special import eval_jacobi
def radial(m,j,r,fixed):
    x=2*r*r-1
    h=1e-5
    f=lambda r: r**m*eval_jacobi(j,0,m,2*r*r-1)*((1-r*r) if fixed else 1)
    # analytic derivative via jacobi derivative
    P=eval_jacobi(j,0,m,x); dP=0.5*(j+m+1)*eval_jacobi(j-1,1,m+1,x)*4*r if j>0 else 0*r
    w=(1-r*r) if fixed else 1+0*r; dw=-2*r if fixed else 0*r
    g=r**m*P*w; dg=(m*r**(m-1) if m else 0*r)*P*w+r**m*dP*w+r**m*P*dw
    return g,dg
def basis(modes,pts,fixed,par):
    r,t,z=pts; A=np.zeros((4,r.size,len(modes)))
    for k,(m,n,j) in enumerate(modes):
        g,dg=radial(m,j,r,fixed); c,s=np.cos(m*t-n*z),np.sin(m*t-n*z)
        if par=='c': A[:,:,k]=[g*c,dg*c,-m*g*s,n*g*s]
        else: A[:,:,k]=[g*s,dg*s,m*g*c,-n*g*c]
    return A   # value, d_rho, d_theta, d_zeta
def setup(L,M,N,NFP,nr,nt,nz,Rb,Zb):
    x,w=np.polynomial.legendre.leggauss(nr); x=(x+1)/2; w=w/2
    t=2*np.pi*np.arange(nt)/nt; z=2*np.pi/NFP*np.arange(nz)/nz
    r,t,z=[a.ravel() for a in np.meshgrid(x,t,z,indexing='ij')]
    W=(w[:,None,None]*np.ones((nr,nt,nz))).ravel()*(2*np.pi/nt)*(2*np.pi/nz)
    pts=(r,t,z)
    def modes(kind):
        o=[]
        for m in range(M+1):
            for n in range(-N,N+1):
                if m==0 and n<0: continue
                if m==0 and n==0 and kind=='s': continue
                for j in range((L-m)//2+1): o.append((m,n*NFP,j))
        return o
    mR,mZ,mL=modes('c'),modes('s'),modes('s')
    return dict(pts=pts,W=W,mR=mR,mZ=mZ,mL=mL,BR=basis(mR,pts,1,'c'),BZ=basis(mZ,pts,1,'s'),BL=basis(mL,pts,0,'s'),
      R0=sum(basis([(m,n,0)],pts,0,'c')[:,:,0]*v for m,n,v in Rb),Z0=sum(basis([(m,n,0)],pts,0,'s')[:,:,0]*v for m,n,v in Zb))
