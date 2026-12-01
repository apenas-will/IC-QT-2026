OPENQASM 2.0;
include "qelib1.inc";
qreg q[7];
u(pi/2,0,pi) q[2];
cx q[0],q[2];
u(pi/2,0,pi) q[2];
