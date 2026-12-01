OPENQASM 2.0;
include "qelib1.inc";
qreg q[10];
u(pi/2,0,pi) q[6];
cx q[5],q[6];
u(pi/2,0,pi) q[6];
