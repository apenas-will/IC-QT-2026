OPENQASM 2.0;
include "qelib1.inc";
qreg q[9];
u(pi/2,0,pi) q[4];
cx q[5],q[4];
u(pi/2,0,pi) q[4];
