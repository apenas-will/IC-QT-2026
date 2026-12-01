OPENQASM 2.0;
include "qelib1.inc";
qreg q[6];
cswap q[0],q[2],q[3];
cswap q[1],q[4],q[2];
u(pi/2,0,pi) q[2];
cswap q[1],q[5],q[3];
