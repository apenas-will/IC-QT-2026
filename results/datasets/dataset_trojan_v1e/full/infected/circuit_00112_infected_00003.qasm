OPENQASM 2.0;
include "qelib1.inc";
qreg q[15];
u(0,0,-pi/2) q[7];
cx q[8],q[7];
u(0,0,pi/2) q[7];
