OPENQASM 2.0;
include "qelib1.inc";
qreg q[9];
u(pi/2,0,pi) q[0];
cx q[7],q[0];
u(pi/2,0,pi) q[0];
