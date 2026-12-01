OPENQASM 2.0;
include "qelib1.inc";
qreg q[9];
u(0,0,-pi/2) q[3];
cx q[7],q[3];
u(0,0,pi/2) q[3];
