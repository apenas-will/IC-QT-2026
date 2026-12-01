OPENQASM 2.0;
include "qelib1.inc";
qreg q[3];
cswap q[0],q[2],q[1];
u(pi/2,0,pi) q[2];
