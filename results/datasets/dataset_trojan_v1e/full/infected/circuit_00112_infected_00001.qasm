OPENQASM 2.0;
include "qelib1.inc";
qreg q[15];
u(0,0,-pi/2) q[0];
cx q[14],q[0];
u(0,0,pi/2) q[0];
