OPENQASM 2.0;
include "qelib1.inc";
qreg q[3];
cswap q[0],q[2],q[1];
u(pi,pi/2,pi/2) q[0];
